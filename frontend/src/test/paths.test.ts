import { describe, expect, it } from "vitest";
import { fileUrlToPath } from "./paths";

describe("fileUrlToPath (Windows-safe, #17 review)", () => {
  it("keeps POSIX paths", () => {
    expect(fileUrlToPath(new URL("file:///Users/x/Rubrica/frontend/"))).toBe("/Users/x/Rubrica/frontend/");
  });

  it("drops the leading slash before a Windows drive letter", () => {
    expect(fileUrlToPath(new URL("file:///C:/Users/x/Rubrica/frontend/"))).toBe("C:/Users/x/Rubrica/frontend/");
    expect(fileUrlToPath(new URL("file:///d:/repo/"))).toBe("d:/repo/");
  });

  it("decodes spaces and other escapes", () => {
    expect(fileUrlToPath(new URL("file:///Users/x/My%20Projects/frontend/"))).toBe("/Users/x/My Projects/frontend/");
  });
});
