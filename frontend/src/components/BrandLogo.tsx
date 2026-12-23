import React from 'react';

interface BrandLogoProps {
  className?: string;
  size?: 'sm' | 'md';
}

export default function BrandLogo({ className = '', size = 'md' }: BrandLogoProps) {
  const isSmall = size === 'sm';

  return (
    <div className={`inline-flex items-center gap-2.5 shrink-0 ${className}`}>
      <img
        src="/logo-mark.png"
        alt=""
        aria-hidden="true"
        width={isSmall ? 46 : 52}
        height={isSmall ? 32 : 36}
        className={`${isSmall ? 'h-8' : 'h-9'} w-auto object-contain shrink-0 drop-shadow-[0_0_8px_rgba(56,189,248,0.22)]`}
      />

      <div className="flex flex-col">
        <span className="font-sans font-semibold tracking-[-0.02em] text-[15px] text-white leading-none">
          OpenPlanet
        </span>
        <span className="font-sans text-[10px] font-medium tracking-[0.14em] uppercase text-slate-400 mt-0.5 leading-none">
          Risk Intelligence
        </span>
      </div>
    </div>
  );
}
