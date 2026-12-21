import { expect, it } from "vitest";
import { setHome, tildify } from "./paths";

it("shows paths under home with ~ and leaves others alone", () => {
  setHome("/Users/ada/");
  expect(tildify("/Users/ada/code/shop")).toBe("~/code/shop");
  expect(tildify("/Users/ada")).toBe("~");
  expect(tildify("/Users/adam/x")).toBe("/Users/adam/x");
  expect(tildify("/tmp/x")).toBe("/tmp/x");
});
