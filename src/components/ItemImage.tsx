import { useEffect, useState } from "react";
import { getCategoryMeta } from "../utils/format";

interface ItemImageProps {
  src: string;
  fallbackSrc?: string;
  name: string;
  category: string;
  size?: "sm" | "md" | "lg";
}

function getInitials(name: string): string {
  const cleaned = name.replace(/#\d+/, "").trim();
  const words = cleaned.split(/\s+/).filter(Boolean);
  if (words.length === 0) return "?";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}

export function ItemImage({ src, fallbackSrc, name, category, size = "md" }: ItemImageProps) {
  const [stage, setStage] = useState<"primary" | "fallback" | "placeholder">(
    src ? "primary" : fallbackSrc ? "fallback" : "placeholder"
  );

  useEffect(() => {
    setStage(src ? "primary" : fallbackSrc ? "fallback" : "placeholder");
  }, [src, fallbackSrc]);

  const meta = getCategoryMeta(category);
  const sizeClass =
    size === "lg" ? "item-img-box lg" : size === "sm" ? "item-img-box sm" : "item-img-box md";

  if (stage === "placeholder") {
    return (
      <div
        className={`${sizeClass} item-img-placeholder`}
        style={{ background: meta.bg, borderColor: `${meta.color}44`, color: meta.color }}
        aria-label={name}
      >
        <span className="placeholder-initials">{getInitials(name)}</span>
        <span className="placeholder-cat">{meta.short}</span>
      </div>
    );
  }

  const currentUrl = stage === "primary" ? src : fallbackSrc || "";

  return (
    <div className={sizeClass} style={{ background: meta.bg }}>
      <img
        src={currentUrl}
        alt={name}
        loading="lazy"
        decoding="async"
        className="item-sprite"
        onError={() => {
          if (stage === "primary" && fallbackSrc) {
            setStage("fallback");
          } else {
            setStage("placeholder");
          }
        }}
      />
    </div>
  );
}
