import type { CSSProperties } from "react";

import styles from "./Icon.module.css";

type IconProps = {
  /** URL of a single-colour SVG, e.g. from `core/icons`. */
  src: string;
  /** Accessible name; icons without one are decorative. */
  label?: string;
  size?: number;
  className?: string;
};

/** An SVG icon drawn in the current text colour. */
export function Icon({ src, label, size = 24, className }: IconProps) {
  const style = { "--icon-url": `url("${src}")`, width: size, height: size } as CSSProperties;
  return (
    <span
      className={className ? `${styles.icon} ${className}` : styles.icon}
      style={style}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  );
}
