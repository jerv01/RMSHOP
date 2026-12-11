// @vitest-environment node
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(process.cwd(), "src/index.css"), "utf8");

function token(name: string): string {
  const value = new RegExp(`--${name}:\\s*(#[0-9a-f]{6})`, "i").exec(css)?.[1];
  if (!value) throw new Error(`Falta el color ${name}`);
  return value;
}
function luminance(hex: string): number {
  const channels = hex
    .slice(1)
    .match(/../g)!
    .map((channel) => {
      const value = parseInt(channel, 16) / 255;
      return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
    });
  return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
}
function contrast(a: string, b: string): number {
  const values = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (values[0] + 0.05) / (values[1] + 0.05);
}

describe("HU-62: contraste WCAG calculado sobre los colores de producción", () => {
  const combinations = [
    ...["background", "surface", "surface-alt"].flatMap((background) =>
      ["foreground", "muted", "accent-sale", "accent-success", "accent-warning"].map(
        (foreground) => [foreground, background],
      ),
    ),
    ["primary-foreground", "primary"],
    ["primary-foreground", "accent-sale"],
    ["primary-foreground", "muted"],
  ];
  it.each(combinations)("%s sobre %s >= 4.5:1", (foreground, background) => {
    const ratio = contrast(token(foreground), token(background));
    console.info(`${foreground}/${background}: ${ratio.toFixed(2)}:1`);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });
  it.each([
    ["color-error-text", "#fff5f6"],
    ["accent-success", "#f4faf7"],
    ["color-warning-text", "#fffbf0"],
    ["color-warning-text", "#eceff1"],
  ])("avisos %s sobre %s >= 4.5:1", (foreground, background) => {
    expect(contrast(token(foreground), background)).toBeGreaterThanOrEqual(4.5);
  });
  it("mantiene texto base, placeholders opacos y foco con contorno y contraste de respaldo", () => {
    expect(css).toContain("font-size: 1rem");
    expect(css).toMatch(/::placeholder\s*\{[^}]*color: var\(--muted\);[^}]*opacity: 1/s);
    expect(css).toMatch(
      /\*:focus-visible\s*\{[^}]*outline: 2px solid var\(--foreground\);[^}]*box-shadow: 0 0 0 2px var\(--background\)/s,
    );
  });
});
