import React, { useState, useRef, useEffect, useMemo } from 'react';
import { Search, Check } from 'lucide-react';

/**
 * Score how closely a suggestion matches the active query.
 * Lower score = better match (0 exact, 1 prefix, 2 word-boundary, 3 substring).
 */
function getMatchRank(itemLower, queryLower) {
  if (!queryLower) return 1;
  if (itemLower === queryLower) return 0;
  if (itemLower.startsWith(queryLower)) return 1;

  const idx = itemLower.indexOf(queryLower);
  if (idx === -1) return -1;
  if (idx > 0 && /[\s(/.\-_+]/.test(itemLower[idx - 1])) return 2;
  return 3;
}

/**
 * High-performance, accessible Search-as-you-type input with dropdown suggestions.
 * Supports both single-value inputs (e.g. Degree) and comma-separated token lists (e.g. Skills).
 */
export default function SearchAsYouTypeInput({
  value = '',
  onChange,
  suggestions = [],
  placeholder = '',
  isMulti = false,
  className = '',
  maxSuggestions = 100,
  showOnFocus = isMulti,
  required = false
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const wrapperRef = useRef(null);
  const inputRef = useRef(null);
  const listRef = useRef(null);

  // Extract the active query segment
  const activeQuery = useMemo(() => {
    if (!isMulti) return value.trim().toLowerCase();
    const parts = value.split(',');
    return (parts[parts.length - 1] || '').trim().toLowerCase();
  }, [value, isMulti]);

  // Already selected items in multi-value mode
  const selectedSet = useMemo(() => {
    if (!isMulti) return new Set();
    return new Set(
      value
        .split(',')
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean)
    );
  }, [value, isMulti]);

  // Ranked and filtered suggestions
  const { visibleSuggestions, totalMatches, totalAvailable } = useMemo(() => {
    const unselected = isMulti
      ? suggestions.filter((item) => !selectedSet.has(item.toLowerCase()))
      : suggestions;

    if (!activeQuery) {
      if (!showOnFocus) {
        return { visibleSuggestions: [], totalMatches: 0, totalAvailable: unselected.length };
      }
      return {
        visibleSuggestions: unselected.slice(0, maxSuggestions),
        totalMatches: unselected.length,
        totalAvailable: unselected.length
      };
    }

    const ranked = [];
    unselected.forEach((item, originalIdx) => {
      const rank = getMatchRank(item.toLowerCase(), activeQuery);
      if (rank !== -1) {
        ranked.push({ item, rank, originalIdx });
      }
    });

    ranked.sort((a, b) => a.rank - b.rank || a.originalIdx - b.originalIdx);

    return {
      visibleSuggestions: ranked.slice(0, maxSuggestions).map((r) => r.item),
      totalMatches: ranked.length,
      totalAvailable: unselected.length
    };
  }, [suggestions, selectedSet, isMulti, activeQuery, showOnFocus, maxSuggestions]);

  // Close dropdown on outside click
  useEffect(() => {
    const handleOutsideClick = (e) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutsideClick);
    document.addEventListener('touchstart', handleOutsideClick);
    return () => {
      document.removeEventListener('mousedown', handleOutsideClick);
      document.removeEventListener('touchstart', handleOutsideClick);
    };
  }, []);

  // Keep keyboard-highlighted item scrolled into view
  useEffect(() => {
    if (!isOpen || highlightedIndex < 0 || !listRef.current) return;
    const activeEl = listRef.current.children[highlightedIndex];
    if (activeEl && typeof activeEl.scrollIntoView === 'function') {
      activeEl.scrollIntoView({ block: 'nearest' });
    }
  }, [highlightedIndex, isOpen]);

  const handleSelectSuggestion = (selectedText) => {
    if (isMulti) {
      const parts = value.split(',');
      const priorParts = parts.slice(0, parts.length - 1).map((p) => p.trim()).filter(Boolean);
      const newParts = [...priorParts, selectedText];
      onChange(newParts.join(', ') + ', ');
      setHighlightedIndex(0);
    } else {
      onChange(selectedText);
      setIsOpen(false);
      setHighlightedIndex(-1);
    }
    if (inputRef.current) {
      inputRef.current.focus();
    }
  };

  const handleKeyDown = (e) => {
    if (!isOpen || visibleSuggestions.length === 0) {
      if (e.key === 'ArrowDown' && visibleSuggestions.length > 0) {
        setIsOpen(true);
        setHighlightedIndex(0);
        e.preventDefault();
      }
      return;
    }

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setHighlightedIndex((prev) =>
        prev < visibleSuggestions.length - 1 ? prev + 1 : 0
      );
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setHighlightedIndex((prev) =>
        prev > 0 ? prev - 1 : visibleSuggestions.length - 1
      );
    } else if (e.key === 'Enter' || (e.key === 'Tab' && activeQuery)) {
      if (highlightedIndex >= 0 && highlightedIndex < visibleSuggestions.length) {
        e.preventDefault();
        handleSelectSuggestion(visibleSuggestions[highlightedIndex]);
      }
    } else if (e.key === 'Tab') {
      setIsOpen(false);
      setHighlightedIndex(-1);
    } else if (e.key === 'Escape') {
      setIsOpen(false);
      setHighlightedIndex(-1);
    }
  };

  const highlightMatch = (text, query) => {
    if (!query) return text;
    const idx = text.toLowerCase().indexOf(query.toLowerCase());
    if (idx === -1) return text;
    const before = text.substring(0, idx);
    const match = text.substring(idx, idx + query.length);
    const after = text.substring(idx + query.length);
    return (
      <>
        {before}
        <strong className="sayt-match-highlight">{match}</strong>
        {after}
      </>
    );
  };

  const showEmptyCustomHint = isOpen && isMulti && activeQuery && visibleSuggestions.length === 0;
  const headerText = activeQuery
    ? totalMatches > visibleSuggestions.length
      ? `Showing top ${visibleSuggestions.length} of ${totalMatches} matches — type more to refine`
      : `${totalMatches} match${totalMatches === 1 ? '' : 'es'} found (Tab or Enter to add)`
    : totalAvailable > visibleSuggestions.length
      ? `Showing ${visibleSuggestions.length} of ${totalAvailable} available — type to filter all`
      : `All ${totalAvailable} available options — type to filter or click to add`;

  return (
    <div className="sayt-container" ref={wrapperRef}>
      <input
        ref={inputRef}
        type="text"
        className={`auth-input sayt-input ${className}`}
        placeholder={placeholder}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
          setIsOpen(true);
          setHighlightedIndex(0);
        }}
        onFocus={() => {
          if (visibleSuggestions.length > 0 || (isMulti && showOnFocus)) {
            setIsOpen(true);
            setHighlightedIndex(0);
          }
        }}
        onKeyDown={handleKeyDown}
        required={required}
        autoComplete="off"
      />

      {isOpen && visibleSuggestions.length > 0 && (
        <div
          className="sayt-dropdown animate-scale-in"
          onMouseDown={(e) => e.preventDefault()}
        >
          <div className="sayt-dropdown-header">
            <Search size={12} />
            <span>{headerText}</span>
          </div>
          <ul className="sayt-list" role="listbox" ref={listRef}>
            {visibleSuggestions.map((item, idx) => (
              <li
                key={item}
                role="option"
                aria-selected={idx === highlightedIndex}
                className={`sayt-item ${idx === highlightedIndex ? 'active' : ''}`}
                onMouseEnter={() => setHighlightedIndex(idx)}
                onClick={() => handleSelectSuggestion(item)}
              >
                <span className="sayt-item-text">
                  {highlightMatch(item, activeQuery)}
                </span>
                <span className="sayt-action-hint">
                  <Check size={13} className="sayt-check-icon" />
                  <span>Select</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {showEmptyCustomHint && (
        <div
          className="sayt-dropdown animate-scale-in"
          onMouseDown={(e) => e.preventDefault()}
        >
          <div className="sayt-dropdown-header">
            <Search size={12} />
            <span>No catalog match — type a comma (,) to keep "{activeQuery}"</span>
          </div>
        </div>
      )}
    </div>
  );
}
