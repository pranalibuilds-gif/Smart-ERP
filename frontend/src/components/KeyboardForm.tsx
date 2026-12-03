"use client";

import {
  type FormEvent,
  type FormHTMLAttributes,
  type KeyboardEvent,
  type ReactNode,
} from "react";

type Props = Omit<FormHTMLAttributes<HTMLFormElement>, "onSubmit"> & {
  children: ReactNode;
  onSubmit(event: FormEvent<HTMLFormElement>): void;
};

export function KeyboardForm({ children, onSubmit, ...props }: Props) {
  function onKeyDown(event: KeyboardEvent<HTMLFormElement>) {
    props.onKeyDown?.(event);
    if (event.defaultPrevented) return;
    if (event.ctrlKey && event.key === "Enter") {
      event.preventDefault();
      event.currentTarget.requestSubmit();
      return;
    }
    if (event.key !== "Enter") return;
    const target = event.target;
    if (!(target instanceof HTMLInputElement)) return;
    if (["button", "submit", "checkbox", "radio", "file"].includes(target.type)) {
      return;
    }
    event.preventDefault();
    const controls = Array.from(
      event.currentTarget.querySelectorAll<HTMLElement>(
        'input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), button:not([disabled])',
      ),
    ).filter((element) => element.tabIndex !== -1);
    const index = controls.indexOf(target);
    const next = controls[index + 1];
    if (next) next.focus();
    else event.currentTarget.requestSubmit();
  }

  return (
    <form
      {...props}
      data-hotkey-form
      onKeyDown={onKeyDown}
      onSubmit={onSubmit}
    >
      {children}
    </form>
  );
}
