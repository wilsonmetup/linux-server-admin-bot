import { useEffect, useRef } from "react";

/** Moves the focus to the title, or after a change of view the keyboard would restart from the top. */
export function Header({ title, back }: { title: string; back: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  return (
    <header>
      <button type="button" className="link" onClick={back}>
        <span aria-hidden="true">‹ </span>Situazione
      </button>
      <h1 ref={heading} tabIndex={-1}>
        {title}
      </h1>
    </header>
  );
}
