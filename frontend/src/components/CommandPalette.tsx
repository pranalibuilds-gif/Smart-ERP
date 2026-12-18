"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import { globalSearch } from "@/lib/api";
import type { GlobalSearchResult } from "@/lib/types";

const groupNames: Record<GlobalSearchResult["entity_type"], string> = {
  ledger: "Ledgers",
  stock_item: "Stock Items",
  voucher: "Vouchers",
  sales_document: "Sales Documents",
};

const entityOrder: GlobalSearchResult["entity_type"][] = [
  "ledger",
  "stock_item",
  "voucher",
  "sales_document",
];

export function CommandPalette() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<GlobalSearchResult[]>([]);
  const [activeIndex, setActiveIndex] = useState(0);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const grouped = useMemo(
    () =>
      entityOrder
        .map((type) => ({
          type,
          results: results.filter((result) => result.entity_type === type),
        }))
        .filter((group) => group.results.length > 0),
    [results],
  );

  const close = useCallback(() => {
    setOpen(false);
    setQuery("");
    setResults([]);
    setError("");
  }, []);

  const navigateTo = useCallback(
    (result: GlobalSearchResult) => {
      close();
      router.push(result.route);
    },
    [close, router],
  );

  function changeQuery(value: string) {
    setQuery(value);
    if (value.trim().length < 2) {
      setResults([]);
      setError("");
      setLoading(false);
    } else {
      setLoading(true);
    }
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        event.stopPropagation();
        setOpen(true);
        return;
      }
      if (!open) return;
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        close();
      } else if (event.key === "ArrowDown" && results.length > 0) {
        event.preventDefault();
        event.stopPropagation();
        setActiveIndex((index) => (index + 1) % results.length);
      } else if (event.key === "ArrowUp" && results.length > 0) {
        event.preventDefault();
        event.stopPropagation();
        setActiveIndex((index) => (index - 1 + results.length) % results.length);
      } else if (event.key === "Enter" && results[activeIndex]) {
        event.preventDefault();
        event.stopPropagation();
        navigateTo(results[activeIndex]);
      }
    }
    document.addEventListener("keydown", onKeyDown);
    const onOpenSearch = () => setOpen(true);
    document.addEventListener("smarterp:open-search", onOpenSearch);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("smarterp:open-search", onOpenSearch);
    };
  }, [activeIndex, close, navigateTo, open, results]);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  useEffect(() => {
    const trimmed = query.trim();
    if (!open || trimmed.length < 2) return;
    let active = true;
    const timeout = window.setTimeout(() => {
      void globalSearch(trimmed, 5)
        .then((rows) => {
          if (active) {
            setResults(rows);
            setActiveIndex(0);
            setError("");
          }
        })
        .catch((reason: unknown) => {
          if (active) {
            setResults([]);
            setError(reason instanceof Error ? reason.message : "Search failed.");
          }
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, 200);
    return () => {
      active = false;
      window.clearTimeout(timeout);
    };
  }, [open, query]);

  let flatIndex = 0;
  return (
    <>
      {open && (
        <div
          className="command-backdrop"
          data-command-palette-open="true"
          data-modal="open"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) close();
          }}
        >
          <section aria-label="Global search" aria-modal="true" className="command-palette" role="dialog">
            <div className="command-search">
              <span aria-hidden="true">⌕</span>
              <input
                ref={inputRef}
                aria-label="Search ledgers, items, vouchers, and sales documents"
                onChange={(event) => changeQuery(event.target.value)}
                placeholder="Search this company…"
                value={query}
              />
              <kbd>ESC</kbd>
            </div>
            <div className="command-results">
              {query.trim().length < 2 && (
                <p className="muted command-hint">Type at least 2 characters to search.</p>
              )}
              {loading && <p className="muted command-hint">Searching…</p>}
              {error && <p className="form-error command-hint" role="alert">{error}</p>}
              {!loading && !error && query.trim().length >= 2 && results.length === 0 && (
                <p className="muted command-hint">No matching records.</p>
              )}
              {grouped.map((group) => (
                <div className="command-group" key={group.type}>
                  <p className="eyebrow">{groupNames[group.type]}</p>
                  {group.results.map((result) => {
                    const index = flatIndex++;
                    return (
                      <button
                        className={index === activeIndex ? "command-result active" : "command-result"}
                        key={`${result.entity_type}-${result.id}`}
                        onClick={() => navigateTo(result)}
                        onMouseEnter={() => setActiveIndex(index)}
                        type="button"
                      >
                        <span>
                          <strong>{result.title}</strong>
                          <small>{result.subtitle || groupNames[result.entity_type]}</small>
                        </span>
                        <span aria-hidden="true">↗</span>
                      </button>
                    );
                  })}
                </div>
              ))}
            </div>
            <footer className="command-footer"><span><kbd>↑</kbd> <kbd>↓</kbd> Navigate</span><span><kbd>↵</kbd> Open</span></footer>
          </section>
        </div>
      )}
    </>
  );
}
