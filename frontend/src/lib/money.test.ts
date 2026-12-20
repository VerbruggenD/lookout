import { describe, expect, it } from "vitest";
import { centsToEuroInput, formatCents, parseEuroToCents } from "@/lib/money";

describe("formatCents", () => {
  it("formats positive amounts with euro sign and thousands separators", () => {
    expect(formatCents(0)).toBe("€0.00");
    expect(formatCents(5)).toBe("€0.05");
    expect(formatCents(100)).toBe("€1.00");
    expect(formatCents(123456)).toBe("€1,234.56");
    expect(formatCents(123456789)).toBe("€1,234,567.89");
  });

  it("formats negative amounts with a leading minus sign", () => {
    expect(formatCents(-1)).toBe("-€0.01");
    expect(formatCents(-1250)).toBe("-€12.50");
    expect(formatCents(-123456)).toBe("-€1,234.56");
  });

  it("formats the maximum int32 balance", () => {
    expect(formatCents(2_147_483_647)).toBe("€21,474,836.47");
  });
});

describe("centsToEuroInput", () => {
  it("renders plain decimal input values without grouping or symbol", () => {
    expect(centsToEuroInput(0)).toBe("0.00");
    expect(centsToEuroInput(5)).toBe("0.05");
    expect(centsToEuroInput(123456)).toBe("1234.56");
    expect(centsToEuroInput(-1250)).toBe("-12.50");
    expect(centsToEuroInput(-5)).toBe("-0.05");
  });
});

describe("parseEuroToCents", () => {
  it("accepts simple dot and comma decimals", () => {
    expect(parseEuroToCents("1234.56")).toBe(123456);
    expect(parseEuroToCents("1234,56")).toBe(123456);
    expect(parseEuroToCents("12.5")).toBe(1250);
    expect(parseEuroToCents("12,5")).toBe(1250);
    expect(parseEuroToCents("0")).toBe(0);
    expect(parseEuroToCents("0.00")).toBe(0);
  });

  it("accepts grouped European and US formats", () => {
    expect(parseEuroToCents("1.234,56")).toBe(123456);
    expect(parseEuroToCents("1,234.56")).toBe(123456);
    expect(parseEuroToCents("1.234.567,89")).toBe(123456789);
    expect(parseEuroToCents("1,234,567.89")).toBe(123456789);
    expect(parseEuroToCents("1.234.567")).toBe(123456700);
    expect(parseEuroToCents("1,234,567")).toBe(123456700);
  });

  it("accepts leading sign and trims surrounding whitespace", () => {
    expect(parseEuroToCents("-12.50")).toBe(-1250);
    expect(parseEuroToCents(" -12,50 ")).toBe(-1250);
    expect(parseEuroToCents("+12.50")).toBe(1250);
    expect(parseEuroToCents(" 1.234,56 ")).toBe(123456);
    expect(parseEuroToCents("-0.00")).toBe(0);
  });

  it("rejects empty, non-numeric and malformed input", () => {
    expect(parseEuroToCents("")).toBeNull();
    expect(parseEuroToCents("   ")).toBeNull();
    expect(parseEuroToCents("abc")).toBeNull();
    expect(parseEuroToCents("€12.50")).toBeNull();
    expect(parseEuroToCents("12.50 EUR")).toBeNull();
    expect(parseEuroToCents("1 234,56")).toBeNull();
    expect(parseEuroToCents("-")).toBeNull();
    expect(parseEuroToCents(".")).toBeNull();
    expect(parseEuroToCents("12.")).toBeNull();
    expect(parseEuroToCents(".50")).toBeNull();
    expect(parseEuroToCents("12..50")).toBeNull();
    expect(parseEuroToCents("1,23,45")).toBeNull();
    expect(parseEuroToCents("1.23,45.67")).toBeNull();
    expect(parseEuroToCents("12,3,456.78")).toBeNull();
    expect(parseEuroToCents("--12.50")).toBeNull();
  });

  it("rejects more than two decimal places", () => {
    expect(parseEuroToCents("12.345")).toBeNull();
    expect(parseEuroToCents("12,345")).toBeNull();
    expect(parseEuroToCents("1.2345")).toBeNull();
    expect(parseEuroToCents("1.234,567")).toBeNull();
  });

  it("rejects absurdly large amounts while accepting the int32 limit", () => {
    expect(parseEuroToCents("21474836.47")).toBe(2_147_483_647);
    expect(parseEuroToCents("21474836.48")).toBeNull();
    expect(parseEuroToCents("99999999999999999999")).toBeNull();
    expect(parseEuroToCents("-21474836.47")).toBe(-2_147_483_647);
    expect(parseEuroToCents("-21474836.48")).toBeNull();
  });
});
