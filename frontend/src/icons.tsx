/** 内联 SVG 图标，统一使用 currentColor，避免额外图标字体与网络请求。 */
import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement>;

function Svg({ children, ...props }: IconProps) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...props}
    >
      {children}
    </svg>
  );
}

export function BrandMark({ size = 34 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" fill="none" aria-hidden="true">
      <rect width="40" height="40" rx="12" fill="#126B5E" />
      <path d="M12 14.5c4.2-2.8 7.8-2.8 12 0" stroke="#F7F8F4" strokeWidth={2.2} strokeLinecap="round" />
      <path d="M13.5 20.5h13" stroke="#F7F8F4" strokeWidth={2.2} strokeLinecap="round" opacity={0.65} />
      <path d="M20 22.5v6.5m0 0 3-3m-3 3-3-3" stroke="#F7F8F4" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function LinkIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M10.5 13.5a3.6 3.6 0 0 0 5.1 0l2.7-2.7a3.6 3.6 0 0 0-5.1-5.1l-1.2 1.2" />
      <path d="M13.5 10.5a3.6 3.6 0 0 0-5.1 0l-2.7 2.7a3.6 3.6 0 0 0 5.1 5.1l1.2-1.2" />
    </Svg>
  );
}

export function ArrowRightIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M4.5 12h15m0 0-5.5-5.5M19.5 12 14 17.5" />
    </Svg>
  );
}

export function DownloadIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M12 4.5v10m0 0 4-4m-4 4-4-4" />
      <path d="M5 16.5v1.6A1.9 1.9 0 0 0 6.9 20h10.2a1.9 1.9 0 0 0 1.9-1.9v-1.6" />
    </Svg>
  );
}

export function XIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M6.5 6.5l11 11m0-11-11 11" />
    </Svg>
  );
}

export function RetryIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M19 12a7 7 0 1 1-2.1-5" />
      <path d="M19.5 4.5V9h-4.4" />
    </Svg>
  );
}

export function TrashIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M5 7h14M10 7V5.4A1.4 1.4 0 0 1 11.4 4h1.2A1.4 1.4 0 0 1 14 5.4V7" />
      <path d="M6.5 7l.8 11.2A1.9 1.9 0 0 0 9.2 20h5.6a1.9 1.9 0 0 0 1.9-1.8L17.5 7" />
      <path d="M10.5 10.5v5.5m3-5.5v5.5" />
    </Svg>
  );
}

export function CheckIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M5 12.5 9.5 17 19 6.8" />
    </Svg>
  );
}

export function AlertIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M12 4.8 3.6 19.2h16.8L12 4.8Z" />
      <path d="M12 10v4.2M12 17.2h.01" />
    </Svg>
  );
}

export function ClockIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <circle cx="12" cy="12" r="8.2" />
      <path d="M12 7.5V12l3 1.8" />
    </Svg>
  );
}

export function VideoIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <rect x="3.2" y="5.4" width="17.6" height="13.2" rx="2.4" />
      <path d="M10.2 9.4l4.6 2.6-4.6 2.6V9.4Z" />
    </Svg>
  );
}

export function AudioIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M9 17.2a2.1 2.1 0 1 1-4.2 0 2.1 2.1 0 0 1 4.2 0Zm0 0V6.4l9-1.9v9.9" />
      <circle cx="16.8" cy="14.4" r="2.1" />
    </Svg>
  );
}

export function ChevronDownIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M6.5 9.5 12 15l5.5-5.5" />
    </Svg>
  );
}

export function ShieldIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M12 3.6 5 6.3v5.2c0 4.2 2.9 7.3 7 8.9 4.1-1.6 7-4.7 7-8.9V6.3L12 3.6Z" />
      <path d="M9.2 11.8l2 2 3.6-3.8" />
    </Svg>
  );
}
