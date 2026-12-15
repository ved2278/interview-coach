// WebSocket client for the local backend, with capped exponential reconnect.

import { parseServerMessage, type ClientMessage, type ServerMessage } from "./protocol";

export type ConnectionStatus = "connecting" | "open" | "closed" | "unauthorized";

export interface BackendEndpoint {
  port: number;
  token: string;
}

export interface ClientOptions {
  onMessage: (msg: ServerMessage) => void;
  onStatus: (status: ConnectionStatus) => void;
  /** Injected for tests; defaults to the browser WebSocket. */
  createSocket?: (url: string) => WebSocket;
  /** Injected for tests; defaults to setTimeout. */
  schedule?: (fn: () => void, ms: number) => unknown;
  maxDelayMs?: number;
}

export const UNAUTHORIZED_CLOSE_CODE = 4401;

export function backoffDelay(attempt: number, maxDelayMs = 10_000): number {
  return Math.min(maxDelayMs, 500 * 2 ** attempt);
}

export class BackendClient {
  private socket: WebSocket | null = null;
  private attempt = 0;
  private stopped = false;
  private readonly opts: Required<Omit<ClientOptions, "onMessage" | "onStatus">> &
    Pick<ClientOptions, "onMessage" | "onStatus">;

  constructor(
    private readonly endpoint: BackendEndpoint,
    options: ClientOptions,
  ) {
    this.opts = {
      createSocket: (url) => new WebSocket(url),
      schedule: (fn, ms) => setTimeout(fn, ms),
      maxDelayMs: 10_000,
      ...options,
    };
  }

  get url(): string {
    const token = encodeURIComponent(this.endpoint.token);
    return `ws://127.0.0.1:${this.endpoint.port}/ws?token=${token}`;
  }

  connect(): void {
    if (this.stopped) return;
    this.opts.onStatus("connecting");
    const ws = this.opts.createSocket(this.url);
    this.socket = ws;
    ws.onopen = () => {
      this.attempt = 0;
      this.opts.onStatus("open");
    };
    ws.onmessage = (ev: MessageEvent) => {
      const msg = typeof ev.data === "string" ? parseServerMessage(ev.data) : null;
      if (msg) this.opts.onMessage(msg);
    };
    ws.onclose = (ev: CloseEvent) => {
      this.socket = null;
      if (ev.code === UNAUTHORIZED_CLOSE_CODE) {
        // Wrong token: retrying cannot help.
        this.opts.onStatus("unauthorized");
        return;
      }
      this.opts.onStatus("closed");
      if (this.stopped) return;
      const delay = backoffDelay(this.attempt++, this.opts.maxDelayMs);
      this.opts.schedule(() => this.connect(), delay);
    };
  }

  send(msg: ClientMessage): boolean {
    if (!this.socket || this.socket.readyState !== 1 /* OPEN */) return false;
    this.socket.send(JSON.stringify(msg));
    return true;
  }

  close(): void {
    this.stopped = true;
    this.socket?.close();
    this.socket = null;
  }
}
