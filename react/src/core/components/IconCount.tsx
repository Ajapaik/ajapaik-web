import { Icon } from "./Icon";

type IconCountProps = {
  icon: string;
  count: number;
  /** The count in words, e.g. "12 photos"; read by screen readers and shown as a tooltip. */
  label: string;
};

/** A number with an icon, e.g. the photo count of an album. */
export function IconCount({ icon, count, label }: IconCountProps) {
  return (
    <span className="d-inline-flex align-items-center gap-1" title={label}>
      <Icon src={icon} size={16} />
      <span aria-hidden="true">{count}</span>
      <span className="visually-hidden">{label}</span>
    </span>
  );
}
