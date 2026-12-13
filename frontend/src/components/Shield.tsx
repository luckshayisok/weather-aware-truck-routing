/** Route letter in a highway-shield outline, used wherever a route is named. */
export function Shield({ letter, size = 28, muted = false }: { letter: string; size?: number; muted?: boolean }) {
  return (
    <svg
      className={muted ? "shield shield--muted" : "shield"}
      width={size}
      height={size}
      viewBox="0 0 32 32"
      role="img"
      aria-label={`Route ${letter}`}
    >
      <path d="M16 1.5c4.2 2.1 8.4 2.7 12.6 2.1-.2 12.1-3.8 20.8-12.6 27-8.8-6.2-12.4-14.9-12.6-27 4.2.6 8.4 0 12.6-2.1Z" />
      <text x="16" y="21" textAnchor="middle">
        {letter}
      </text>
    </svg>
  );
}
