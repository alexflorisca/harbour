/** A pile of coins, drawn up from its foot at `x`, `y`, in the colours of the `.harbour` around it. */
export function CoinPile({ x, y, count }: { x: number; y: number; count: number }) {
  return Array.from({ length: count }, (_, n) => {
    // Small and always the same, so the pile looks put there by hand.
    const cx = x + [0, 1, -0.8, 0.5, -1.1, 0.8, -0.4][n % 7]
    const top = y - 7 - n * 6
    return (
      <g key={n}>
        <path className="harbour-coin-edge" d={`M${cx - 10} ${top}v4.5a10 2.8 0 0 0 20 0V${top}Z`} />
        <ellipse className="harbour-coin" cx={cx} cy={top} rx="10" ry="2.8" />
      </g>
    )
  })
}
