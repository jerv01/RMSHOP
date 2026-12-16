/** Accept a profile URL only; no credentials, redirects or non-Instagram hosts. */
export function instagramProfileUrl(value: string | undefined): string | null {
  try {
    const url = new URL(value?.trim() ?? "");
    const profile = /^\/([a-zA-Z0-9._]{1,30})\/?$/.exec(url.pathname)?.[1];
    const reserved = new Set([
      "p",
      "reel",
      "reels",
      "stories",
      "explore",
      "accounts",
      "direct",
      "about",
      "legal",
      "developer",
      "developers",
    ]);
    if (
      url.protocol !== "https:" ||
      !["instagram.com", "www.instagram.com"].includes(url.hostname) ||
      url.username ||
      url.password ||
      url.port ||
      url.search ||
      url.hash ||
      !profile ||
      reserved.has(profile.toLowerCase())
    )
      return null;
    return url.href;
  } catch {
    return null;
  }
}

/** Único lugar donde se leen las variables de entorno del frontend. */
export const env = {
  instagramUrl: instagramProfileUrl(import.meta.env.VITE_RM_INSTAGRAM_URL),
  apiUrl: (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/+$/, ""),
  clerkPublishableKey: import.meta.env.VITE_CLERK_PUBLISHABLE_KEY ?? "",
  mercadopagoPublicKey: import.meta.env.VITE_MERCADOPAGO_PUBLIC_KEY ?? "",
};
