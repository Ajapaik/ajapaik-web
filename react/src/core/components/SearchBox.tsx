import { useState, type FormEvent } from "react";

import { searchIcon } from "../icons/material";
import { Icon } from "./Icon";
import { InputFieldGroup } from "./InputFieldGroup";

type SearchBoxProps = {
  /** The current search, e.g. from the URL. */
  value: string;
  onSearch: (value: string) => void;
  label?: string;
  placeholder?: string;
  className?: string;
};

/** A search field that searches on submit; it follows `value` when that changes. */
export function SearchBox({
  value,
  onSearch,
  label = "Search",
  placeholder,
  className,
}: SearchBoxProps) {
  const [draft, setDraft] = useState(value);
  const [syncedValue, setSyncedValue] = useState(value);
  if (value !== syncedValue) {
    setSyncedValue(value);
    setDraft(value);
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSearch(draft.trim());
  }

  return (
    <search className={className}>
      <form onSubmit={handleSubmit}>
        <InputFieldGroup
          type="search"
          label={label}
          hideLabel
          placeholder={placeholder}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          addon={
            <button type="submit" className="btn btn-primary">
              <Icon src={searchIcon} label={label} size={20} />
            </button>
          }
        />
      </form>
    </search>
  );
}
