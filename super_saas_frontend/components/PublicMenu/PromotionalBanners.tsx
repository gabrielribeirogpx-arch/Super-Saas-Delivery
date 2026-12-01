import { useRef, useState } from "react";
import type { StorefrontBanner } from "@/components/storefront/types";
import styles from "./PublicMenu.module.css";

interface Props {
  banners: StorefrontBanner[];
  onAction: (banner: StorefrontBanner) => void;
}

export function PromotionalBanners({ banners, onAction }: Props) {
  const track = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState(0);
  if (!banners.length) return null;
  const selected = Math.min(position, banners.length - 1);

  return (
    <section className={styles.bannerSection} aria-label="Banners promocionais">
      <div className={styles.bannerTrack} ref={track} onScroll={(event) => {
        const element = event.currentTarget;
        if (element.clientWidth) setPosition(Math.round(element.scrollLeft / element.clientWidth));
      }}>
        {banners.map((banner, index) => {
          const label = banner.button_label || (banner.action === "coupon" ? "Usar cupom" : "Ver oferta");
          const hasAction = banner.action !== "none";
          return (
            <div className={styles.bannerSlide} data-image-only={banner.image_only || undefined} key={index}>
              <picture>
                {banner.desktop_image_url && <source media="(min-width: 768px)" srcSet={banner.desktop_image_url} />}
                <img src={banner.image_url} alt={banner.image_only ? banner.name : ""} loading={index ? "lazy" : "eager"} />
              </picture>
              {banner.image_only ? (
                hasAction && <button className={styles.bannerImageAction} aria-label={banner.button_label || (banner.action === "coupon" ? "Usar cupom" : banner.name)} type="button" onClick={() => onAction(banner)} />
              ) : (
                <div className={styles.bannerCopy} style={{ color: banner.text_color, textAlign: banner.position, background: `rgb(0 0 0 / ${banner.overlay}%)` }}>
                  {banner.title && <h2>{banner.title}</h2>}
                  {banner.subtitle && <p>{banner.subtitle}</p>}
                  {hasAction && <button type="button" style={{ backgroundColor: banner.button_color }} onClick={() => onAction(banner)}>{label}</button>}
                </div>
              )}
            </div>
          );
        })}
      </div>
      {banners.length > 1 && <div className={styles.bannerPages}>
        {banners.map((_, index) => <button type="button" key={index} aria-label={`Ir ao banner ${index + 1}`} aria-current={selected === index ? "true" : undefined} onClick={() => {
          const element = track.current;
          element?.scrollTo({ left: index * element.clientWidth });
        }} />)}
      </div>}
    </section>
  );
}
