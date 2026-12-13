export function fmtCoord(value) {
  if (value === null || value === undefined) return "—";
  return Number(value).toFixed(5);
}

export function fmtKnots(value) {
  if (value === null || value === undefined) return "—";
  return `${Number(value).toFixed(1)} 节`;
}

export function fmtDeg(value) {
  if (value === null || value === undefined) return "—";
  return `${Number(value).toFixed(1)}°`;
}

export function shortHex(hex, n = 16) {
  if (!hex) return "";
  return hex.length > n ? `${hex.slice(0, n)}…` : hex;
}

// 船舶 MMSI 固定九位；不足九位即判比特截断，页面不得渲染为齐套。
export const MMSI_MIN_DIGITS = 9;

export function mmsiDigits(value) {
  if (value === null || value === undefined) return 0;
  const text = String(value);
  return text.replace(/[^0-9]/g, "").length;
}

export function isMmsiTruncated(value) {
  return mmsiDigits(value) < MMSI_MIN_DIGITS;
}

export function mmsiDisplay(value) {
  const text = value === null || value === undefined ? "—" : String(value);
  if (isMmsiTruncated(value)) {
    return `${text}（截断 ${mmsiDigits(value)}/${MMSI_MIN_DIGITS} 位）`;
  }
  return text;
}
