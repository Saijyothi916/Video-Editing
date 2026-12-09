// SVG previews of the sticker shapes drawn by captions/ass.py (vector paths in the render).
const PATHS: Record<string, string> = {
  arrow: "M5 42 H62 V24 L95 50 L62 76 V58 H5 Z",
  pointer: "M40 95 V35 C40 28 50 28 50 35 V55 C50 48 60 48 60 55 V58 C60 51 70 51 70 58 V62 C70 55 80 55 80 62 V80 C80 90 72 95 65 95 Z M40 60 C40 52 30 52 30 60 V75 C30 85 35 92 40 95",
  chevrons: "M10 20 L35 50 L10 80 L22 80 L47 50 L22 20 Z M45 20 L70 50 L45 80 L57 80 L82 50 L57 20 Z",
  star: "M50 5 L61 38 L96 38 L68 58 L79 92 L50 71 L21 92 L32 58 L4 38 L39 38 Z",
  burst: "M50 2 L58 30 L84 14 L70 40 L98 50 L70 60 L84 86 L58 70 L50 98 L42 70 L16 86 L30 60 L2 50 L30 40 L16 14 L42 30 Z",
  sparkle: "M50 2 C54 36 64 46 98 50 C64 54 54 64 50 98 C46 64 36 54 2 50 C36 46 46 36 50 2 Z",
  heart: "M50 90 C20 68 5 50 5 32 C5 16 18 6 31 6 C40 6 47 11 50 19 C53 11 60 6 69 6 C82 6 95 16 95 32 C95 50 80 68 50 90 Z",
  check: "M8 52 L22 38 L40 56 L80 14 L94 28 L40 84 Z",
  cross: "M18 6 L50 38 L82 6 L94 18 L62 50 L94 82 L82 94 L50 62 L18 94 L6 82 L38 50 L6 18 Z",
  circle: "M50 6 A44 44 0 1 1 49.9 6 Z M50 16 A34 34 0 1 0 50.1 16 Z",
  dot: "M50 20 A30 30 0 1 1 49.9 20 Z",
  underline: "M4 60 C30 44 70 40 96 52 L94 62 C70 52 32 56 8 70 Z",
  like: "M10 45 H28 V92 H10 Z M34 45 L52 10 C60 10 64 16 62 26 L58 40 H86 C93 40 97 47 94 54 L84 86 C82 90 78 92 74 92 H34 Z",
  bell: "M50 8 C66 8 76 22 76 38 V60 L88 74 H12 L24 60 V38 C24 22 34 8 50 8 Z M40 80 C40 90 60 90 60 80 Z",
};

export function StickerGlyph({ shape, size, color, outline }: { shape: string; size: number; color: string; outline: string }) {
  const d = PATHS[shape] || PATHS.star;
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" style={{ overflow: "visible", display: "block" }}>
      <path d={d} fill={color} fillRule="evenodd" stroke={outline} strokeWidth={4} strokeLinejoin="round" />
    </svg>
  );
}

export const SHAPES = Object.keys(PATHS);
