interface SpikeMarkLogoProps {
  size?: number;
  className?: string;
}

export function SpikeMarkLogo({ size = 18, className = "" }: SpikeMarkLogoProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      className={className}
      aria-hidden="true"
    >
      <defs>
        {/* Dynamic gradient blending gold and brand coral */}
        <linearGradient id="lotusMainGrad" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#fff3d1" />
          <stop offset="35%" stopColor="#f7d070" />
          <stop offset="70%" stopColor="currentColor" />
          <stop offset="100%" stopColor="#a9583e" />
        </linearGradient>

        {/* Darker shadow gradient for background petals */}
        <linearGradient id="lotusBackGrad" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="currentColor" />
          <stop offset="100%" stopColor="#752e1b" />
        </linearGradient>

        {/* Central glowing core */}
        <radialGradient id="lotusGlow" cx="50%" cy="58%" r="40%">
          <stop offset="0%" stopColor="#fffbee" />
          <stop offset="50%" stopColor="#f7d070" stopOpacity="0.4" />
          <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* Radial soft glow behind the core */}
      <circle cx="50" cy="55" r="28" fill="url(#lotusGlow)" opacity="0.7" />

      {/* Back petals for deep visual context */}
      <path d="M 50 80 C 35 60, 20 40, 28 25 C 33 22, 42 42, 50 80 Z" fill="url(#lotusBackGrad)" />
      <path d="M 50 80 C 65 60, 80 40, 72 25 C 67 22, 58 42, 50 80 Z" fill="url(#lotusBackGrad)" />

      {/* Middle outer petals */}
      <path d="M 50 80 C 25 72, 12 55, 18 36 C 26 31, 38 52, 50 80 Z" fill="url(#lotusMainGrad)" />
      <path d="M 50 80 C 75 72, 88 55, 82 36 C 74 31, 62 52, 50 80 Z" fill="url(#lotusMainGrad)" />

      {/* Inner flanking petals */}
      <path d="M 50 80 C 38 66, 28 44, 34 28 C 40 25, 45 48, 50 80 Z" fill="url(#lotusMainGrad)" />
      <path d="M 50 80 C 62 66, 72 44, 66 28 C 60 25, 55 48, 50 80 Z" fill="url(#lotusMainGrad)" />

      {/* Prominent upright center petal */}
      <path d="M 50 80 C 42 60, 42 30, 50 12 C 58 30, 58 60, 50 80 Z" fill="url(#lotusMainGrad)" stroke="#fff8e7" strokeWidth="0.55" />

      {/* Detailed glowing pistil base */}
      <circle cx="50" cy="52" r="3.5" fill="#fff8e7" />
      <path d="M 50 48 L 50 41 M 47 49 L 41 45 M 53 49 L 59 45 M 48 52 L 43 55 M 52 52 L 57 55" stroke="#fff8e7" strokeWidth="1" strokeLinecap="round" opacity="0.95" />

      {/* Elegant supporting bottom sepals/leaves */}
      <path d="M 50 81 C 34 81, 22 83, 12 75 C 22 67, 38 71, 50 81 Z" fill="#9e4e36" opacity="0.95" />
      <path d="M 50 81 C 66 81, 78 83, 88 75 C 78 67, 62 71, 50 81 Z" fill="#9e4e36" opacity="0.95" />
      <path d="M 50 81 C 40 84, 30 84, 24 87 C 32 85, 42 83, 50 81 Z" fill="#752e1b" />
      <path d="M 50 81 C 60 84, 70 84, 76 87 C 68 85, 58 83, 50 81 Z" fill="#752e1b" />
    </svg>
  );
}
