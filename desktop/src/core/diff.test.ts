import { expect, it } from "vitest";
import { parseDiff } from "./diff";

const TEXT = `diff --git a/src/cart.py b/src/cart.py
index 1111111..2222222 100644
--- a/src/cart.py
+++ b/src/cart.py
@@ -1,3 +1,4 @@
+# fixed
 def apply(total):
-    return total
--- a SQL comment
+    return round(total)
 
diff --git a/tests/test_new.py b/tests/test_new.py
new file mode 100644
--- /dev/null
+++ b/tests/test_new.py
@@ -0,0 +1 @@
+def test_x(): pass`;

it("splits files and numbers their lines", () => {
  const [cart, added] = parseDiff(TEXT);
  expect(cart?.path).toBe("src/cart.py");
  expect([cart?.added, cart?.removed]).toEqual([2, 2]);
  expect(cart?.lines.map((l) => `${l.kind}:${l.old ?? ""}:${l.new ?? ""}`)).toEqual([
    "hunk::",
    "add::1",
    "ctx:1:2",
    "del:2:",
    "del:3:",
    "add::3",
    "ctx:4:4",
  ]);
  expect(added?.status).toBe("added");
  expect(added?.path).toBe("tests/test_new.py");
});

it("reads an empty diff as no files", () => {
  expect(parseDiff("")).toEqual([]);
});
