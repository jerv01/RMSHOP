/** Detección de números de tarjeta en el chat (AC-HU-54-5). Misma regla que el backend:
 * 13 a 19 dígitos, con espacios o guiones opcionales, que pasan la verificación de Luhn. */

const CARD_CANDIDATE = /(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)/g;

export const CARD_DATA_REPLY =
  "Por tu seguridad, no compartas datos de tarjeta en el chat: no los uso ni los guardo. " +
  "El pago lo haces tú en la pasarela de pago; pídeme «quiero pagar» y te llevo al resumen.";

function luhnValid(digits: string): boolean {
  let total = 0;
  for (let index = 0; index < digits.length; index++) {
    let value = Number(digits[digits.length - 1 - index]);
    if (index % 2 === 1) {
      value *= 2;
      if (value > 9) value -= 9;
    }
    total += value;
  }
  return total % 10 === 0;
}

function isCard(candidate: string): boolean {
  return luhnValid(candidate.replace(/\D/g, ""));
}

export function containsCardNumber(text: string): boolean {
  return [...text.matchAll(CARD_CANDIDATE)].some(([match]) => isCard(match));
}

/** Deja solo los 4 últimos dígitos: `•••• 1111`. */
export function maskCardNumbers(text: string): string {
  return text.replace(CARD_CANDIDATE, (match) =>
    isCard(match) ? `•••• ${match.replace(/\D/g, "").slice(-4)}` : match,
  );
}
