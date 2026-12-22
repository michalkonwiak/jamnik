import { expect, test } from "vitest";
import { placeIn } from "./files";

const named = ["src/cart.py", "README.md"];
const roots = ["/w/run-1", "/home/me/shop"];

test.each([
  ["src/cart.py", { path: "src/cart.py", line: 1 }],
  ["./src/cart.py:42", { path: "src/cart.py", line: 42 }],
  ["src/cart.py:42-50", { path: "src/cart.py", line: 42 }],
  ["src/cart.py#L7-L9", { path: "src/cart.py", line: 7 }],
  ["/home/me/shop/src/cart.py:3:5", { path: "src/cart.py", line: 3 }],
  ["/w/run-1/README.md", { path: "README.md", line: 1 }],
])("%s names a file", (text, place) => {
  expect(placeIn(text, named, roots)).toEqual(place);
});

test.each(["cart.total", "src/other.py:3", "/etc/passwd", "https://example.com/README.md", ""])(
  "%s names no file here",
  (text) => {
    expect(placeIn(text, named, roots)).toBeNull();
  },
);
