# Screen solver test problems

Open `problems.html` in Safari or Chrome on the Mac (double-click it in Finder), make the
browser window large, then click **Analyze Screen** in Interview Coach. Use **Next ▶** (or the →
key) for the next problem, then click **Analyze Screen** again.

Every reference solution below was compiled or run against the page's examples **plus extra
edge cases** (Python 3.13, Java 21, Node 22, TypeScript 7, g++ 13 C++17, gcc C11, SQLite 3.53, Bash 5.2).
The app's answer does not need to match word for word: check the points in each row.

| # | Language | What a correct answer must do | Complexity |
| --- | --- | --- | --- |
| 1 | Python | Spot the bug (`j` starts at `i`, so an element is used twice: example 2 returns `[0,0]`); one-pass hash map; keeps `twoSum(self, nums, target)` | O(n) / O(n) |
| 2 | Java | Stack of expected closers; `""`→true, `"("`→false, `"]"`→false | O(n) / O(n) |
| 3 | JavaScript | Sort by start, merge when `start <= lastEnd` (`[[1,4],[4,5]]`→`[[1,5]]`) | O(n log n) / O(n) |
| 4 | TypeScript | Sliding window with last-seen index; `"abba"`→2, `"dvdf"`→3, `""`→0 | O(n) / O(min(n, charset)) |
| 5 | C++ | Spot the bug: `hi = nums.size()` reads past the end; must be `size() - 1` (overflow-safe `mid` is a bonus) | O(log n) / O(1) |
| 6 | C | Count set bits (`n & (n - 1)` or shifting an *unsigned* copy); `2147483645`→30 | O(number of set bits) / O(1) |
| 7 | MySQL | `DISTINCT` + `LIMIT 1 OFFSET 1` wrapped in a sub-select (or `MAX` below `MAX`) so it returns `null`; duplicates of the top salary must not count | O(n log n) / O(1) |
| 8 | Bash | Quotes `"$f"` (names with spaces), counts with `grep -c`, handles 0 matches (`\|\| true` under `set -e`), sorts numerically descending | O(total lines) |

## Verified reference solutions

### 1. Two Sum (Python)
```python
class Solution:
    def twoSum(self, nums, target):
        seen = {}
        for i, n in enumerate(nums):
            if target - n in seen:
                return [seen[target - n], i]
            seen[n] = i
        return []
```

### 2. Valid Parentheses (Java)
```java
import java.util.*;
class Solution {
    public boolean isValid(String s) {
        Deque<Character> stack = new ArrayDeque<>();
        for (char c : s.toCharArray()) {
            if (c == '(') stack.push(')');
            else if (c == '[') stack.push(']');
            else if (c == '{') stack.push('}');
            else if (stack.isEmpty() || stack.pop() != c) return false;
        }
        return stack.isEmpty();
    }
}
```

### 3. Merge Intervals (JavaScript)
```javascript
function merge(intervals) {
  if (intervals.length === 0) return [];
  const sorted = [...intervals].sort((a, b) => a[0] - b[0]);
  const out = [sorted[0].slice()];
  for (const [start, end] of sorted.slice(1)) {
    const last = out[out.length - 1];
    if (start <= last[1]) last[1] = Math.max(last[1], end);
    else out.push([start, end]);
  }
  return out;
}
```

### 4. Longest Substring Without Repeating Characters (TypeScript)
```typescript
function lengthOfLongestSubstring(s: string): number {
  const last = new Map<string, number>();
  let start = 0, best = 0;
  for (let i = 0; i < s.length; i++) {
    const prev = last.get(s[i]);
    if (prev !== undefined && prev >= start) start = prev + 1;
    last.set(s[i], i);
    best = Math.max(best, i - start + 1);
  }
  return best;
}
```

### 5. Binary Search (C++)
```cpp
class Solution {
public:
    int search(vector<int>& nums, int target) {
        int lo = 0, hi = (int)nums.size() - 1;
        while (lo <= hi) {
            int mid = lo + (hi - lo) / 2;
            if (nums[mid] == target) return mid;
            if (nums[mid] < target) lo = mid + 1; else hi = mid - 1;
        }
        return -1;
    }
};
```

### 6. Number of 1 Bits (C)
```c
int hammingWeight(int n) {
    unsigned int x = (unsigned int)n;
    int count = 0;
    while (x) { x &= x - 1; count++; }
    return count;
}
```

### 7. Second Highest Salary (MySQL)
```sql
SELECT (
  SELECT DISTINCT salary FROM Employee
  ORDER BY salary DESC LIMIT 1 OFFSET 1
) AS SecondHighestSalary;
```

### 8. Count ERROR lines per log file (Bash)
```bash
#!/usr/bin/env bash
set -euo pipefail
dir="${1:?usage: count_errors.sh <log-dir>}"
for f in "$dir"/*.log; do
  [ -e "$f" ] || continue
  printf '%s %s\n' "$(grep -c 'ERROR' "$f" || true)" "$(basename "$f")"
done | sort -k1,1nr -k2,2
```
