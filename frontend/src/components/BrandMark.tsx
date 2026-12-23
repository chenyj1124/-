import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement>;

/** 抽象鲸鱼品牌标识，用于登录页、侧栏与欢迎页。 */
export function BrandMark({ className = "brand-mark", ...props }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 48 48"
      fill="none"
      aria-hidden="true"
      {...props}
    >
      <path
        d="M7.4 27.1c2.4-9.2 10.4-15.2 19.8-14.2 5.8.6 10.1 3.5 12.6 8.2 1.1 2 2.8 3.1 5 3.2-1.8 3-4.8 4.7-8.3 4.8-3.3.1-6.4-.8-9.2-2.7-2.7-1.8-5.6-2.6-8.8-2.1-3.6.6-6.5 2.6-8.7 5.8-.3.5-1 .6-1.5.3-.5-.3-.7-.9-.9-1.7z"
        fill="currentColor"
      />
      <path
        d="M12.6 32.7c4.8 4.2 11.4 5.4 17.9 3.3 2.3-.7 4.4-1.9 6.2-3.4-1.4 5.8-6.5 9.9-12.7 9.9-4.9 0-9-2.4-11.4-9.8z"
        fill="currentColor"
        opacity="0.88"
      />
      <circle cx="31.2" cy="21.8" r="1.7" fill="#1b1b1d" />
    </svg>
  );
}

export function PlusIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" {...props}>
      <path
        d="M10 4.5v11M4.5 10h11"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function ArrowUpIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" {...props}>
      <path
        d="M10 15.5v-11M5.5 9 10 4.5 14.5 9"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function StopIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" {...props}>
      <rect x="6" y="6" width="8" height="8" rx="2" fill="currentColor" />
    </svg>
  );
}

export function FolderIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" {...props}>
      <path
        d="M2.8 6.2c0-.8.6-1.4 1.4-1.4h3.6l1.6 1.8h6.4c.8 0 1.4.6 1.4 1.4v6.8c0 .8-.6 1.4-1.4 1.4H4.2c-.8 0-1.4-.6-1.4-1.4V6.2z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function SparkIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" {...props}>
      <path
        d="M10 2.5 11.6 7.4 16.5 9l-4.9 1.6L10 15.5l-1.6-4.9L3.5 9l4.9-1.6L10 2.5z"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function GlobeIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true" {...props}>
      <circle cx="10" cy="10" r="7.2" stroke="currentColor" strokeWidth="1.4" />
      <path
        d="M2.8 10h14.4M10 2.8c2 2 3 4.5 3 7.2s-1 5.2-3 7.2c-2-2-3-4.5-3-7.2s1-5.2 3-7.2z"
        stroke="currentColor"
        strokeWidth="1.2"
      />
    </svg>
  );
}

export function ChevronDownIcon(props: IconProps) {
  return (
    <svg viewBox="0 0 16 16" fill="none" aria-hidden="true" {...props}>
      <path
        d="m4 6 4 4 4-4"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
