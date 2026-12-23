'use client';
import { useState, useEffect } from 'react';

export function useProgressiveText(
  text: string | null,
  wordsPerSecond = 18,
): string {
  const [count, setCount] = useState(0);

  useEffect(() => {
    if (!text) return;
    const words = text.split(' ');
    let idx = 0;
    const interval = Math.round(1000 / wordsPerSecond);
    const timer = setInterval(() => {
      idx++;
      setCount(idx);
      if (idx >= words.length) clearInterval(timer);
    }, interval);
    return () => clearInterval(timer);
  }, [text, wordsPerSecond]);

  if (!text) return '';
  return text.split(' ').slice(0, Math.max(1, count)).join(' ');
}
