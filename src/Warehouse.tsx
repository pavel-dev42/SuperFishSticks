/** Isometric drawing in the coordinate system of the pallet. */
function Carton({ x, y, light = false }: { x: number; y: number; light?: boolean }) {
  return (
    <g transform={`translate(${x} ${y})`} stroke="currentColor" strokeLinejoin="round" strokeWidth="1">
      <path d="M-41 -52 0 -70 41 -52 0 -34Z" fill={light ? "url(#top-bright)" : "url(#top)"} />
      <path d="M-41 -52 0 -34V0L-41 -18Z" fill={light ? "url(#face-bright)" : "url(#face)"} />
      <path d="M0 -34 41 -52V-18L0 0Z" fill="#22160f" />
      <path d="M0 -34 41 -52V-18L0 0Z" fill="url(#hatch)" />
      <path d="M-24 -44.5 17 -62.5 25 -59 -16 -41V-32L-24 -35.5Z"
        fill="#ff892b" fillOpacity=".42" strokeWidth=".7" />
      <path d="M-20 -43 21 -61M-41 -52 0 -34 41 -52M21 -43V-32" fill="none" strokeWidth=".7" />
      <g transform="matrix(1 .439 0 1 -37 -36)" stroke="none" fill="currentColor">
        <path d="M0 0H13V9H0Z" opacity=".8" />
        <path d="M2 1H3V6H2ZM4 1H4.6V6H4ZM6 1H8V6H6ZM9 1H9.6V6H9ZM10 1H11V6H10ZM2 7H11V7.5H2Z" fill="#361a0c" />
        <path d="M16 6H21V7H16ZM16 8H23V9H16Z" />
      </g>
      <g transform="matrix(1 -.439 0 1 26 -20)" strokeWidth="1.2" fill="none">
        <path d="M0 1V-6L-2 -3M0 -6 2 -3M6 1V-6L4 -3M6 -6 8 -3M-3 3H9" />
      </g>
      <path d="M4 -32 14 -36.5M4 -29.5 11 -32.5" opacity=".7" />
    </g>
  );
}

export function Warehouse() {
  return (
    <svg viewBox="0 0 580 186" fill="none" aria-hidden="true" className="warehouse">
      <defs>
        <linearGradient id="top" x2=".7" y2="1">
          <stop stopColor="#2b190e" /><stop offset="1" stopColor="#75340f" />
        </linearGradient>
        <linearGradient id="face" x2="1" y2=".2">
          <stop stopColor="#301a0f" /><stop offset="1" stopColor="#54240e" />
        </linearGradient>
        <linearGradient id="top-bright" x2="1" y2="1">
          <stop stopColor="#833b12" /><stop offset="1" stopColor="#ff7622" />
        </linearGradient>
        <linearGradient id="face-bright" x2="0" y2="1">
          <stop stopColor="#bb4d10" /><stop offset="1" stopColor="#622309" />
        </linearGradient>
        <pattern id="grid" width="86" height="38" patternUnits="userSpaceOnUse" x="0" y="12">
          <path d="M0 0 86 38M0 38 86 0" stroke="currentColor" strokeOpacity=".22" strokeWidth=".7" />
        </pattern>
        <pattern id="hatch" width="4" height="4" patternUnits="userSpaceOnUse">
          <path d="M-1 1 1 -1M0 4 4 0M3 5 5 3" stroke="currentColor" strokeOpacity=".48" strokeWidth=".55" />
        </pattern>
        <g id="cross" stroke="currentColor">
          <path d="M-4 0H4M0 -4V4" />
        </g>
        <g id="rail" stroke="currentColor" fill="#311a0f" strokeWidth=".85">
          <path d="M0 0H134V3H0ZM0 10H134V13H0ZM2 3H15V10H2ZM60 3H74V10H60ZM119 3H132V10H119Z" />
          <path d="M3 4H14V9H3ZM61 4H73V9H61ZM120 4H131V9H120Z" fill="url(#hatch)" stroke="none" />
        </g>
      </defs>
      <path fill="url(#grid)" d="M0 0H580V186H0Z" />
      <path stroke="currentColor" strokeOpacity=".46" strokeWidth=".8" strokeDasharray="4 4"
        d="M0 12 430 202M129 183 559 -7M86 50V168M172 12V145M301 0V175M430 13V140M516 12V160M110 32H525M30 154H550" />
      <g opacity=".8">
        {[[86, 50], [172, 12], [129, 145], [430, 50], [473, 145], [516, 88], [43, 107], [301, 175]].map(
          ([x, y]) => <use key={x} href="#cross" x={x} y={y} />
        )}
      </g>
      <g opacity=".4">
        <Carton x={152} y={105} />
        <Carton x={109} y={124} />
      </g>
      <g opacity=".57">
        <Carton x={454} y={97} />
        <Carton x={497} y={116} />
        <Carton x={411} y={116} />
        <Carton x={454} y={135} />
      </g>
      <g transform="translate(301 160)">
        <path fill="#180e09" stroke="currentColor" d="M0 0 -134 -59 -44 -99 90 -40Z" />
        <use href="#rail" transform="matrix(-1 -.442 0 1 0 0)" />
        <use href="#rail" transform="matrix(.672 -.297 0 1 0 0)" />
        <Carton x={-43} y={-59} />
        <Carton x={-86} y={-40} />
        <Carton x={0} y={-40} />
        <Carton x={43} y={-21} />
        <Carton x={-43} y={-21} />
        <Carton x={0} y={-2} />
        <Carton x={0} y={-76} />
        <Carton x={43} y={-57} />
        <Carton x={-43} y={-57} />
        <Carton x={0} y={-38} light />
      </g>
      <g stroke="currentColor" strokeWidth=".8">
        <path d="M212 82 164 34H91M374 61 410 25H490M388 141 410 163H516" />
        <path d="M91 34H118M470 25H490M493 163H516" strokeWidth="3" />
        <circle cx="212" cy="82" r="2.5" fill="currentColor" />
        <circle cx="374" cy="61" r="2.5" fill="currentColor" />
        <circle cx="388" cy="141" r="2.5" fill="currentColor" />
      </g>
    </svg>
  );
}
