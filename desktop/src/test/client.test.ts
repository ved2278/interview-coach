import { BackendClient, backoffDelay, UNAUTHORIZED_CLOSE_CODE, type ConnectionStatus } from "../lib/client";

class FakeSocket {
  static instances: FakeSocket[] = [];
  readyState = 0;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: unknown }) => void) | null = null;
  onclose: ((ev: { code: number }) => void) | null = null;
  constructor(public url: string) {
    FakeSocket.instances.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close() {
    this.readyState = 3;
  }
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  serverClose(code: number) {
    this.readyState = 3;
    this.onclose?.({ code });
  }
}

function setup() {
  FakeSocket.instances = [];
  const statuses: ConnectionStatus[] = [];
  const messages: unknown[] = [];
  const timers: { fn: () => void; ms: number }[] = [];
  const client = new BackendClient(
    { port: 9123, token: "tok en/+" },
    {
      onStatus: (s) => statuses.push(s),
      onMessage: (m) => messages.push(m),
      createSocket: (url) => new FakeSocket(url) as unknown as WebSocket,
      schedule: (fn, ms) => timers.push({ fn, ms }),
    },
  );
  return { client, statuses, messages, timers };
}

describe("BackendClient", () => {
  it("connects to loopback with the encoded token", () => {
    const { client } = setup();
    client.connect();
    expect(FakeSocket.instances[0].url).toBe("ws://127.0.0.1:9123/ws?token=tok%20en%2F%2B");
  });

  it("only sends when open and parses messages", () => {
    const { client, statuses, messages } = setup();
    client.connect();
    expect(client.send({ type: "ping" })).toBe(false);
    const sock = FakeSocket.instances[0];
    sock.open();
    expect(statuses).toEqual(["connecting", "open"]);
    expect(client.send({ type: "control", action: "start" })).toBe(true);
    expect(JSON.parse(sock.sent[0])).toEqual({ type: "control", action: "start" });
    sock.onmessage?.({ data: '{"type":"pong"}' });
    sock.onmessage?.({ data: "garbage" });
    expect(messages).toEqual([{ type: "pong" }]);
  });

  it("reconnects with capped backoff and resets after success", () => {
    const { client, timers } = setup();
    client.connect();
    FakeSocket.instances[0].serverClose(1006);
    FakeSocket.instances[0].serverClose(1006); // stray duplicate close is harmless
    expect(timers[0].ms).toBe(500);
    timers[0].fn();
    FakeSocket.instances[1].serverClose(1006);
    expect(timers[2].ms).toBe(2000);
    timers[2].fn();
    FakeSocket.instances[2].open();
    FakeSocket.instances[2].serverClose(1006);
    expect(timers[timers.length - 1].ms).toBe(500);
    expect(backoffDelay(10)).toBe(10_000);
  });

  it("stops retrying on an unauthorized close or after close()", () => {
    const a = setup();
    a.client.connect();
    FakeSocket.instances[0].serverClose(UNAUTHORIZED_CLOSE_CODE);
    expect(a.statuses[a.statuses.length - 1]).toBe("unauthorized");
    expect(a.timers).toHaveLength(0);

    const b = setup();
    b.client.connect();
    b.client.close();
    FakeSocket.instances[0].serverClose(1000);
    expect(b.timers).toHaveLength(0);
  });
});
