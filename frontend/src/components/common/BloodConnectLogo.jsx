export default function BloodConnectLogo({
  variant = 'full',
  theme = 'light',
  size = 'md',
  showTagline = false,
  className = '',
}) {
  const iconSizes = {
    sm: 'w-8 h-8',
    md: 'w-10 h-10',
    lg: 'w-12 h-12',
    xl: 'w-16 h-16',
  };

  const titleSizes = {
    sm: 'text-lg',
    md: 'text-xl',
    lg: 'text-2xl',
    xl: 'text-3xl',
  };

  const isDark = theme === 'dark';

  if (variant === 'full-svg') {
    return (
      <img
        src="/branding/bloodconnect-logo.svg"
        alt="BloodConnect — Donate • Connect • Save Lives"
        className={`h-12 w-auto object-contain select-none ${className}`}
      />
    );
  }

  if (variant === 'icon') {
    return (
      <img
        src="/branding/bloodconnect-icon.svg"
        alt="BloodConnect"
        className={`${iconSizes[size] || iconSizes.md} object-contain shrink-0 select-none ${className}`}
      />
    );
  }

  return (
    <div className={`inline-flex items-center gap-2.5 select-none ${className}`}>
      <img
        src="/branding/bloodconnect-icon.svg"
        alt=""
        aria-hidden="true"
        className={`${iconSizes[size] || iconSizes.md} object-contain shrink-0 drop-shadow-xs`}
      />
      <div className="flex flex-col leading-none">
        <span className={`${titleSizes[size] || titleSizes.md} font-extrabold tracking-tight`}>
          <span className={isDark ? 'text-white' : 'text-[#7F1D1D]'}>Blood</span>
          <span className={isDark ? 'text-red-400' : 'text-red-600'}>Connect</span>
        </span>
        {showTagline && (
          <span
            className={`text-[10px] font-semibold tracking-wider uppercase mt-1 ${
              isDark ? 'text-red-200/90' : 'text-surface-500'
            }`}
          >
            Donate &bull; Connect &bull; Save Lives
          </span>
        )}
      </div>
    </div>
  );
}
