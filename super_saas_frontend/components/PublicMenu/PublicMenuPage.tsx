"use client";

import Image from "next/image";
import Link from "next/link";
import { CSSProperties, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, Flame, Smartphone } from "lucide-react";

import { CheckoutModal } from "@/components/CheckoutModal";
import { OrderSummary } from "@/components/storefront/OrderSummary";
import { getLatestCachedTrackingOrder, getOpenOrderSummary, setOpenOrderSummary, TRACKING_ORDER_UPDATED_EVENT, type CachedTrackingOrder } from "@/lib/orderTrackingCache";
import CustomerInstallPrompt from "@/components/pwa/CustomerInstallPrompt";
import { CustomerBottomNav } from "@/components/storefront/CustomerBottomNav";
import { ItemDetailSheet } from "@/components/ItemDetailSheet";
import { CartItemWithModifiers, PublicMenuCategory, PublicMenuItem, PublicMenuResponse } from "@/components/storefront/types";
import { formatCurrencyFromCents } from "@/lib/currency";
import { hasRequiredCustomization, shouldOpenCustomization } from "@/lib/productCustomization";
import {
  addConfiguredCartItem,
  clearStorefrontCart,
  getCartItemCount,
  getCartTotalInCents,
  getStorefrontCartKey,
  readStorefrontCart,
  writeStorefrontCart,
} from "@/lib/storefrontCart";

import { CategoryIcon } from "./CategoryIcon";
import { PromotionalBanners } from "./PromotionalBanners";
import type { StorefrontDesign } from "@/components/storefront/types";
import styles from "./PublicMenu.module.css";

type ThemeMode = "white" | "dark";

interface PublicMenuPageProps {
  menu: PublicMenuResponse;
  enableCart?: boolean;
  forcedTheme?: ThemeMode;
  onPreviewThemeChange?: (theme: ThemeMode) => void;
  hideThemeToggle?: boolean;
}

const normalizeMenuText = (value: string) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

const getItemBadge = (item: PublicMenuItem) => {
  if (item.featured || item.is_popular) return { label: "Destaque", className: styles.badgeAccent };
  if ((item.tags ?? []).some((tag) => tag.toLowerCase() === "especial")) return { label: "Especial", className: styles.badgeGreen };
  if ((item.tags ?? []).some((tag) => tag.toLowerCase() === "novo")) return { label: "Novo", className: styles.badgeCoral };
  return null;
};

export function PublicMenuPage({ menu, enableCart = true, forcedTheme, onPreviewThemeChange, hideThemeToggle = false }: PublicMenuPageProps) {
  const merchantAccent = menu.public_settings?.primary_color;
  const premiumAccent = merchantAccent && /^#[0-9a-f]{6}$/i.test(merchantAccent) && merchantAccent.toLowerCase() !== "#dc2626" ? merchantAccent : "#dc2626";
  const rgb = [1, 3, 5].map(offset => parseInt(premiumAccent.slice(offset, offset + 2), 16) / 255).map(value => value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4);
  const premiumInk = .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2] > .179 ? "#17110a" : "#ffffff";
  const usesDefaultTemplate = menu.public_settings?.primary_color?.toLowerCase() === "#dc2626";
  const actionIconTone = menu.public_settings?.storefront_design?.action_icon_tone;
  const secondaryColor = menu.public_settings?.secondary_color;
  const displayFont = menu.public_settings?.font_family;
  const buttonRadius = menu.public_settings?.button_radius;
  const menuStyle = {
    "--premium-accent": premiumAccent,
    "--premium-ink": premiumInk,
    "--action-icon-ink": actionIconTone === "light" ? "#ffffff" : actionIconTone === "dark" ? "#17110a" : premiumInk,
    "--accent": premiumAccent,
    "--accent-text": premiumAccent,
    "--pill-underline": premiumAccent,
    "--add-btn-bg": premiumAccent,
    "--cart-total": premiumAccent,
    "--badge-special": secondaryColor && /^#[0-9a-f]{6}$/i.test(secondaryColor) ? secondaryColor : "#111827",
    "--button-radius": `${typeof buttonRadius === "number" && buttonRadius >= 0 && buttonRadius <= 32 ? buttonRadius : 12}px`,
    "--font-display": displayFont || "Inter",
    "--font-body": displayFont || "Inter",
  } as CSSProperties;
  const [theme, setTheme] = useState<ThemeMode>(forcedTheme ?? (menu.public_settings?.theme === "dark" ? "dark" : "white"));
  const themeStorageKey = `menu-theme:${menu.slug}`;
  const [hydratedThemeKey, setHydratedThemeKey] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [activeCategory, setActiveCategory] = useState("all");
  const [cartItems, setCartItems] = useState<CartItemWithModifiers[]>([]);
  const [hydratedCartStorageKey, setHydratedCartStorageKey] = useState<string | null>(null);
  const [popItemId, setPopItemId] = useState<number | null>(null);
  const [checkoutOpen, setCheckoutOpen] = useState(false);
  const [recentOrder, setRecentOrder] = useState<CachedTrackingOrder | null>(null);
  const [summaryOrder, setSummaryOrder] = useState<CachedTrackingOrder | null>(null);

  useEffect(() => {
    if (!enableCart) return;
    const previousTitle = document.title;
    document.title = `${menu.tenant.name} | Cardápio`;
    let appleTitle = document.head.querySelector('meta[name="apple-mobile-web-app-title"]') as HTMLMetaElement | null;
    const originalAppleTitle = appleTitle?.content;
    if (!appleTitle) {
      appleTitle = document.createElement("meta");
      appleTitle.name = "apple-mobile-web-app-title";
      document.head.appendChild(appleTitle);
    }
    appleTitle.content = menu.tenant.name;
    return () => {
      document.title = previousTitle;
      if (originalAppleTitle === undefined) appleTitle.remove();
      else appleTitle.content = originalAppleTitle;
    };
  }, [enableCart, menu.tenant.name]);

  useEffect(() => {
    if (!enableCart) return;
    setSummaryOrder(getOpenOrderSummary(menu.slug));
    const refreshRecent = () => setRecentOrder(getLatestCachedTrackingOrder(menu.slug));
    refreshRecent();
    window.addEventListener(TRACKING_ORDER_UPDATED_EVENT, refreshRecent);
    return () => window.removeEventListener(TRACKING_ORDER_UPDATED_EVENT, refreshRecent);
  }, [menu.slug, enableCart]);

  const [selectedItem, setSelectedItem] = useState<PublicMenuItem | null>(null);
  const closeItemDetail = useCallback(() => setSelectedItem(null), []);

  const cartStorageKey = useMemo(() => getStorefrontCartKey(menu.slug), [menu.slug]);

  useEffect(() => {
    if (forcedTheme) {
      setTheme(forcedTheme);
      return;
    }

    const storedTheme = localStorage.getItem(themeStorageKey);
    setTheme(storedTheme === "dark" || storedTheme === "white" ? storedTheme : menu.public_settings?.theme === "dark" ? "dark" : "white");
    setHydratedThemeKey(themeStorageKey);
  }, [forcedTheme, menu.public_settings?.theme, themeStorageKey]);

  useEffect(() => {
    if (forcedTheme || hydratedThemeKey !== themeStorageKey) return;
    localStorage.setItem(themeStorageKey, theme);
  }, [forcedTheme, theme, hydratedThemeKey, themeStorageKey]);

  useEffect(() => {
    if (!enableCart) {
      setHydratedCartStorageKey(cartStorageKey);
      return;
    }
    try {
      setCartItems(readStorefrontCart<CartItemWithModifiers>(window.localStorage, menu.slug));
    } catch {
      // Ignora erro de parse para não quebrar o cardápio público.
    } finally {
      setHydratedCartStorageKey(cartStorageKey);
    }
  }, [cartStorageKey, menu.slug, enableCart]);

  useEffect(() => {
    if (!enableCart || hydratedCartStorageKey !== cartStorageKey) return;
    writeStorefrontCart(window.localStorage, menu.slug, cartItems);
    window.dispatchEvent(new CustomEvent("storefront-cart-change"));
  }, [cartItems, cartStorageKey, hydratedCartStorageKey, menu.slug, enableCart]);


  const normalizedSections = useMemo(() => {
    const sections = [...menu.categories];
    if (menu.items_without_category.length > 0) {
      sections.push({ id: -1, name: "Sem categoria", sort_order: Number.MAX_SAFE_INTEGER, items: menu.items_without_category });
    }
    return sections;
  }, [menu.categories, menu.items_without_category]);

  const filteredSections = useMemo(() => {
    const query = normalizeMenuText(searchQuery.trim());
    return normalizedSections
      .filter((section) => activeCategory === "all" || String(section.id) === activeCategory)
      .map((section) => ({
        ...section,
        items: section.items.filter((item) => {
          if (item.is_active === false || item.isAvailable === false) return false;
          if (!query) return true;
          return normalizeMenuText(`${item.name} ${item.description ?? ""} ${section.name}`).includes(query);
        }),
      }))
      .filter((section) => section.items.length > 0);
  }, [activeCategory, normalizedSections, searchQuery]);

  const allItems = useMemo(() => normalizedSections.flatMap((section) => section.items), [normalizedSections]);

  const highlightedItems = useMemo(() => {
    return allItems.filter((item) => item.is_active !== false && item.isAvailable !== false)
      .sort((a, b) => {
        const aScore = a.featured ? 100000 : a.orderCount ?? 0;
        const bScore = b.featured ? 100000 : b.orderCount ?? 0;
        return bScore - aScore;
      })
      .slice(0, 5);
  }, [allItems]);

  const cartIsHydrated = hydratedCartStorageKey === cartStorageKey;
  const quantityByItem = useMemo(
    () => cartIsHydrated ? cartItems.reduce<Record<number, number>>((acc, entry) => ({ ...acc, [entry.menuItemId]: acc[entry.menuItemId] ? acc[entry.menuItemId] + entry.quantity : entry.quantity }), {}) : {},
    [cartIsHydrated, cartItems],
  );

  const addToCart = (cartItem: CartItemWithModifiers) => {
    setCartItems((current) => addConfiguredCartItem(current, cartItem));
    setPopItemId(cartItem.menuItemId);
    window.setTimeout(() => setPopItemId(null), 220);
  };

  const addItemWithoutCustomization = (item: PublicMenuItem) => {
      addToCart({
        id: `${item.id}-${Date.now()}`,
        menuItemId: item.id,
        name: item.name,
        price: item.price_cents / 100,
        quantity: 1,
        modifiers: [],
        note: "",
        totalPrice: item.price_cents / 100,
      });
  };

  const handleItemClick = (item: PublicMenuItem) => {
    if (shouldOpenCustomization(item)) {
      setSelectedItem(item);
      return;
    }
    addItemWithoutCustomization(item);
  };

  const cartCount = cartIsHydrated ? getCartItemCount(cartItems) : 0;
  const cartTotal = cartIsHydrated ? getCartTotalInCents(cartItems) : 0;

  const design = menu.public_settings?.storefront_design;
  const couponCodes = menu.public_settings?.banner_coupon_codes;
  const [bannerCoupon, setBannerCoupon] = useState<{ slug: string; code: string } | null>(null);
  const selectedCoupon = bannerCoupon?.slug === menu.slug ? bannerCoupon.code : "";
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Sao_Paulo" }).format(new Date());
  const banners = (design?.banners ?? []).filter((banner) =>
    banner.active && Boolean(banner.image_url) && (!banner.starts_on || banner.starts_on <= today) && (!banner.ends_on || banner.ends_on >= today)
    && (banner.action !== "coupon" || Boolean(banner.target_id && couponCodes?.[banner.target_id]))
    && (banner.action !== "product" || allItems.some((item) => item.id === banner.target_id && item.is_active !== false && item.isAvailable !== false))
    && (banner.action !== "category" || normalizedSections.some((section) => section.id === banner.target_id)));
  const hideDiscovery = searchQuery.trim().length > 0;

  useEffect(() => {
    if (!enableCart) return;
    const openCart = () => setCheckoutOpen(true);
    if (window.location.hash === "#cart") {
      openCart();
      window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    }
    window.addEventListener("storefront-open-cart", openCart);
    return () => window.removeEventListener("storefront-open-cart", openCart);
  }, [enableCart]);

  return (
    <main className={`${styles.page} ${styles.premium} ${usesDefaultTemplate ? styles.defaultTemplate : ""}`} data-theme={theme} data-cart-bar-visible={enableCart && cartCount > 0 ? "true" : "false"} style={menuStyle}>
      <div className={styles.container}>
        {enableCart && recentOrder && <Link
          href={`/pedido/${encodeURIComponent(recentOrder.token)}?tenant=${encodeURIComponent(menu.slug)}`}
          className="my-3 block w-full rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-center text-sm font-semibold text-emerald-800"
        >Abrir mapa do pedido{recentOrder.orderNumber ? ` #${recentOrder.orderNumber}` : ""}</Link>}
        {enableCart && summaryOrder && <div className={styles.summaryOverlay}>
          <div className="mx-auto max-w-xl">
            <OrderSummary order={summaryOrder} onBack={() => {
              setOpenOrderSummary(menu.slug, null);
              setSummaryOrder(null);
            }} />
          </div>
        </div>}

        <MenuHero
          coverUrl={menu.public_settings?.cover_image_url}
          avatarUrl={menu.public_settings?.logo_url}
          storeName={menu.tenant.name}
          slug={menu.slug}
          refinedFallback={usesDefaultTemplate}
          isOpen={Boolean(menu.tenant.is_open ?? menu.tenant.manual_open_status ?? true)}
          deliveryTime={menu.tenant.estimated_prep_time ?? "25-40 min"}
          theme={theme}
          onToggleTheme={() => forcedTheme ? onPreviewThemeChange?.(forcedTheme === "white" ? "dark" : "white") : setTheme((current) => (current === "white" ? "dark" : "white"))}
          hideThemeToggle={hideThemeToggle}
        />

        <MenuInfoBar
          deliveryTime={menu.tenant.estimated_prep_time ?? "25-40 min"}
          deliveryFee={formatCurrencyFromCents(Math.round(Number(menu.tenant.delivery_fee ?? 0) * 100))}
          paymentMethods="Pix, Cartão"
        />

        <MenuSearch onSearch={(query) => { setSearchQuery(query); setActiveCategory("all"); }} searchQuery={searchQuery} />


        {!hideDiscovery && activeCategory === "all" && <PromotionalBanners banners={banners} onAction={(banner) => {
          if (banner.action === "external" && banner.external_url && /^https?:\/\//i.test(banner.external_url)) {
            window.open(banner.external_url, "_blank", "noopener,noreferrer");
          } else if (banner.action === "coupon") {
            const code = banner.target_id && couponCodes?.[banner.target_id];
            if (code) setBannerCoupon({ slug: menu.slug, code });
          } else if (banner.action === "product") {
            const item = allItems.find((entry) => entry.id === banner.target_id);
            if (item) setSelectedItem(item);
          } else if (banner.action === "category" || banner.action === "menu") {
            setActiveCategory(banner.action === "category" ? String(banner.target_id) : "all");
            document.getElementById("storefront-sections")?.scrollIntoView({ block: "start" });
          }
        }} />}

        {selectedCoupon && <p role="status" className={styles.bannerCoupon}>
          Cupom <strong>{selectedCoupon}</strong>{enableCart ? " selecionado para o próximo pedido." : ""}
        </p>}

        {!hideDiscovery && (
          <MenuCategoryNav
            icons={design?.category_icons}
            categories={normalizedSections}
            activeCategory={activeCategory}
            onSelect={(id) => setActiveCategory(id)}
          />
        )}

        {!hideDiscovery && activeCategory === "all" && highlightedItems.length > 0 && <MenuHighlights items={highlightedItems} onAdd={handleItemClick} />}

        <MenuSections icons={design?.category_icons} sections={filteredSections} onAdd={handleItemClick} onCustomize={setSelectedItem} quantityByItem={quantityByItem} popItemId={popItemId} />

        {filteredSections.length === 0 && <div className={styles.empty} role="status">
          <SearchIcon />
          <h2>Nenhum item encontrado</h2>
          <p>{searchQuery.trim() ? "Tente outro nome ou explore o cardápio completo." : "Os produtos disponíveis aparecerão aqui."}</p>
          {(searchQuery.trim() || activeCategory !== "all") && <button type="button" className={styles.resetSearch} onClick={() => { setSearchQuery(""); setActiveCategory("all"); }}>Ver todo o cardápio</button>}
        </div>}

        {enableCart && cartCount > 0 && <MenuCartBar itemCount={cartCount} total={cartTotal} onClick={() => setCheckoutOpen(true)} />}


        {enableCart && <CheckoutModal
          recommendations={[...menu.categories.flatMap(category => category.items), ...(menu.items_without_category ?? [])].filter(item => item.is_active !== false && item.isAvailable !== false && !(item.modifier_groups ?? []).some(group => group.required || group.min_selection > 0))}
          productImages={Object.fromEntries([...menu.categories.flatMap(category => category.items), ...(menu.items_without_category ?? [])].filter(item => item.image_url).map(item => [item.id, item.image_url as string]))}
          initialCouponCode={selectedCoupon}
          isOpen={checkoutOpen}
          onClose={() => setCheckoutOpen(false)}
          cartItems={cartIsHydrated ? cartItems : []}
          onCartChange={(items) => setCartItems(items as CartItemWithModifiers[])}
          onOrderSuccess={() => {
            setBannerCoupon(null);
            setCartItems([]);
            clearStorefrontCart(localStorage, menu.slug);
            setCheckoutOpen(false);
          }}
          tenant={{ slug: menu.slug, store_id: menu.tenant_id, name: menu.tenant.name, delivery_fee: Number(menu.tenant.delivery_fee ?? 0) }}
          theme={theme}
        />}

        {selectedItem ? (
          <ItemDetailSheet
            item={selectedItem}
            onClose={closeItemDetail}
            onAddToCart={(cartItem) => {
              addToCart(cartItem);
              setSelectedItem(null);
            }}
            theme={theme}
          />
        ) : null}

        <MenuInstallSection storeName={menu.tenant.name} interactive={enableCart} />
        <CustomerInstallPrompt storeName={menu.tenant.name} />
        <CustomerBottomNav slug={menu.slug} />
        <MenuFooter />
      </div>
    </main>
  );
}

function MenuInstallSection({ storeName, interactive }: { storeName: string; interactive: boolean }) {
  const [installed, setInstalled] = useState(false);
  useEffect(() => {
    if (!interactive) return;
    const displayMode = window.matchMedia("(display-mode: standalone)");
    const refresh = () => setInstalled(displayMode.matches || Boolean((navigator as Navigator & { standalone?: boolean }).standalone));
    refresh();
    window.addEventListener("appinstalled", refresh);
    displayMode.addEventListener("change", refresh);
    return () => {
      window.removeEventListener("appinstalled", refresh);
      displayMode.removeEventListener("change", refresh);
    };
  }, [interactive]);

  if (interactive && installed) return null;
  return (
    <section className={styles.installSection}>
      <div className={styles.installIntro}>
        <span className={styles.installIcon} aria-hidden="true"><Smartphone size={20} strokeWidth={1.8} /></span>
        <div className={styles.installCopy}>
          <p className={styles.installTitle}>Tenha a {storeName} no seu celular</p>
          <p className={styles.installText}>Peça mais rápido e acompanhe seus pedidos.</p>
        </div>
      </div>
      <button type="button" className={styles.installButton} aria-disabled={!interactive} onClick={interactive ? () => window.dispatchEvent(new CustomEvent("customer-pwa-install-click")) : undefined}>
        Instalar aplicativo <ArrowRight size={17} aria-hidden="true" />
      </button>
    </section>
  );
}

function MenuThemeToggle({ onToggle, theme }: { onToggle: () => void; theme: ThemeMode }) {
  return (
    <button type="button" className={styles.toggle} onClick={onToggle} aria-label="Alternar tema">
      {theme === "white" ? <MoonIcon /> : <SunIcon />}
    </button>
  );
}

function MenuHero({
  coverUrl,
  avatarUrl,
  storeName,
  slug,
  isOpen,
  deliveryTime,
  theme,
  onToggleTheme,
  hideThemeToggle,
  refinedFallback,
}: {
  refinedFallback?: boolean;
  coverUrl?: string | null;
  avatarUrl?: string | null;
  storeName: string;
  slug: string;
  isOpen: boolean;
  deliveryTime: string;
  theme: ThemeMode;
  onToggleTheme: () => void;
  hideThemeToggle?: boolean;
}) {
  return (
    <header className={styles.hero} data-has-cover={Boolean(coverUrl)}>
      {coverUrl ? <Image src={coverUrl} alt={storeName} fill priority sizes="(min-width: 768px) 1020px, 100vw" style={{ objectFit: "cover" }} /> : <PlaceholderIcon className={styles.heroFallback} />}
      <div className={styles.heroOverlay} />
      <div className={styles.heroActions}>
        {hideThemeToggle ? null : <MenuThemeToggle onToggle={onToggleTheme} theme={theme} />}
        <button type="button" className={styles.shareButton} aria-label="Compartilhar cardápio" onClick={async () => {
          const url = window.location.href;
          if (navigator.share) { try { await navigator.share({ title: storeName, url }); } catch { /* Share sheet dismissed. */ } }
          else { try { await navigator.clipboard.writeText(url); } catch { /* Clipboard unavailable. */ } }
        }}><ShareIcon /></button>
      </div>
      <div className={styles.heroContent}>
        <div className={styles.avatar}>
          {avatarUrl ? <Image src={avatarUrl} alt={`Logo ${storeName}`} width={58} height={58} /> : refinedFallback ? <span className={styles.logoFallback} aria-label={`Logo ${storeName}`}>{storeName.trim().split(/\s+/).slice(0, 2).map((word) => Array.from(word)[0]).join("").toUpperCase() || "F"}</span> : <PlaceholderIcon className={styles.imageFallback} />}
        </div>
        <div className={styles.heroInfo}>
          <h1 className={styles.storeName}>{storeName}</h1>
          <div className={styles.meta}>
            <span className={styles.storeStatus} data-open={isOpen}><span className={`${styles.dot} ${isOpen ? "" : styles.closedDot}`} />{isOpen ? "Aberto agora" : "Fechado"}</span>
            <span>• {deliveryTime}</span>
            <span className={styles.storeSlug}>@{slug}</span>
          </div>
        </div>
      </div>
    </header>
  );
}

function MenuInfoBar({ deliveryTime, deliveryFee, paymentMethods }: { deliveryTime: string; deliveryFee: string; paymentMethods: string }) {
  return (
    <section className={styles.infoBar}>
      <div className={styles.chip}><span className={styles.chipHead}><ClockIcon />Entrega</span><strong>{deliveryTime}</strong></div>
      <div className={styles.chip}><span className={styles.chipHead}><PinIcon />Taxa</span><strong>{deliveryFee}</strong></div>
      <div className={styles.chip}><span className={styles.chipHead}><CardIcon />Pagamento</span><strong>{paymentMethods}</strong></div>
    </section>
  );
}

function MenuSearch({ onSearch, searchQuery }: { onSearch: (query: string) => void; searchQuery: string }) {
  const inputRef = useRef<HTMLInputElement>(null);
  return (
    <div className={styles.searchWrap}>
      <div className={styles.searchBox}>
        <SearchIcon className={styles.searchIcon} />
        <input ref={inputRef} type="search" enterKeyHint="search" className={styles.search} value={searchQuery} onChange={(event) => onSearch(event.target.value)} aria-label="Buscar no cardápio" placeholder="O que você quer pedir hoje?" />
        {searchQuery && <button type="button" className={styles.clearSearch} aria-label="Limpar busca" onClick={() => { onSearch(""); inputRef.current?.focus(); }}>×</button>}
      </div>
    </div>
  );
}

function MenuHighlights({ items, onAdd }: { items: PublicMenuItem[]; onAdd: (item: PublicMenuItem) => void }) {
  return (
    <section className={styles.sectionPad}>
      <div className={styles.sectionHeading}><div><h2 className={styles.label}><Flame aria-hidden="true" />Para dar água na boca</h2></div><span className={styles.swipeHint}>Deslize para ver →</span></div>
      <div className={styles.highlights}>
        {items.map((item) => {
          const badge = getItemBadge(item);
          return (
            <button key={item.id} type="button" className={`${styles.highlightCard} ${(item.featured || item.is_popular) ? styles.featured : ""}`} onClick={() => onAdd(item)}>
              <div className={styles.highlightMedia}>{item.image_url ? <Image src={item.image_url} alt={item.name} width={256} height={256} style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : <PlaceholderIcon className={styles.imageFallback} />}</div>
              {badge ? <span className={`${styles.badge} ${badge.className}`}>{badge.label}</span> : null}
              <h3 className={styles.hName}>{item.name}</h3><p className={styles.hDescription}>{item.description}</p>
              <div className={styles.highlightFooter}><span className={styles.hPrice}>{formatCurrencyFromCents(item.price_cents)}</span><span className={styles.highlightAdd} aria-hidden="true">+</span></div>
            </button>
          );
        })}
      </div>
    </section>
  );
}

function MenuCategoryNav({ categories, activeCategory, onSelect, icons }: { icons?: StorefrontDesign["category_icons"]; categories: PublicMenuCategory[]; activeCategory: string; onSelect: (categoryId: string) => void }) {
  return (
    <nav className={styles.categoryNav} aria-label="Categorias do cardápio">
      {[{ id: "all", name: "Todos" }, ...categories.map((category) => ({ id: String(category.id), name: category.name }))].map((category) => (
        <button key={category.id} type="button" className={`${styles.pill} ${activeCategory === category.id ? styles.pillActive : ""}`} aria-current={activeCategory === category.id ? "true" : undefined} onClick={() => onSelect(category.id)}><CategoryIcon name={category.name} selected={icons?.[Number(category.id)]} />{category.name}</button>
      ))}
    </nav>
  );
}

function MenuSections({ sections, onAdd, onCustomize, quantityByItem, popItemId, icons }: { icons?: StorefrontDesign["category_icons"]; sections: PublicMenuCategory[]; onAdd: (item: PublicMenuItem) => void; onCustomize: (item: PublicMenuItem) => void; quantityByItem: Record<number, number>; popItemId: number | null }) {
  return (
    <section id="storefront-sections" className={styles.sectionPad}>
      {sections.map((section) => (
        <div key={section.id}>
          <div className={styles.categoryHeading}><h2 className={styles.sectionTitle}><CategoryIcon name={section.name} selected={icons?.[section.id]} />{section.name === "Sem categoria" ? "Nosso cardápio" : section.name}</h2>
          <span className={styles.sectionSubtitle}>{section.items.length} {section.items.length === 1 ? "item" : "itens"}</span></div>
          <div className={styles.itemGrid}>{section.items.map((item) => (
            <MenuItemCard key={item.id} item={item} onAdd={onAdd} onCustomize={onCustomize} quantity={quantityByItem[item.id] ?? 0} pop={popItemId === item.id} />
          ))}</div>
        </div>
      ))}
    </section>
  );
}

function MenuItemCard({ item, onAdd, onCustomize, quantity, pop }: { item: PublicMenuItem; onAdd: (item: PublicMenuItem) => void; onCustomize: (item: PublicMenuItem) => void; quantity: number; pop: boolean }) {
  const canCustomize = !hasRequiredCustomization(item);
  return (
    <article className={styles.itemCard} onClick={() => onAdd(item)} role="button" tabIndex={0} onKeyDown={(event) => { if (event.target !== event.currentTarget) return; if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onAdd(item); } }}>
      <div className={styles.itemInfo}>
        <h3 className={styles.itemName}>{item.name}</h3>
        <p className={styles.itemDesc}>{item.description}</p>
        <div className={styles.itemFoot}>
          <span className={styles.itemPrice}>{formatCurrencyFromCents(item.price_cents)}</span>
          {(item.tags ?? []).slice(0, 2).map((tag) => <span key={tag} className={styles.tag}>{tag}</span>)}
          {canCustomize ? <button type="button" className={styles.customizeButton} onClick={(event) => { event.stopPropagation(); onCustomize(item); }}>Personalizar</button> : null}
        </div>
      </div>
      <div className={styles.itemMedia}>
        {item.image_url ? <Image src={item.image_url} alt={item.name} fill sizes="110px" style={{ objectFit: "cover" }} /> : <PlaceholderIcon className={styles.imageFallback} />}
      </div>
      <button type="button" aria-label={`Adicionar ${item.name}`} className={`${styles.addBtn} ${pop ? styles.pop : ""}`} onClick={(event) => { event.stopPropagation(); onAdd(item); }}>
        +
        {quantity > 0 ? <span className={styles.qtyBadge}>{quantity}</span> : null}
      </button>
    </article>
  );
}

function MenuCartBar({ itemCount, total, onClick }: { itemCount: number; total: number; onClick: () => void }) {
  return (
    <button type="button" className={styles.cartBar} onClick={onClick}>
      <div className={styles.cartLeft}>
        <span className={styles.cartCount}>{itemCount}</span>
        <span>Ver carrinho</span>
      </div>
      <span className={styles.cartTotal}>{formatCurrencyFromCents(total)}</span>
    </button>
  );
}

function MenuFooter() {
  return <footer className={styles.footer}>Powered by <span>Fomizero</span></footer>;
}

function PlaceholderIcon({ className }: { className?: string }) {
  return (
    <div className={className}>
      <svg width="48" height="48" viewBox="0 0 24 24" fill="none" aria-hidden>
        <path d="M6 18c5 0 10-6 12-12-6 2-12 7-12 12Z" stroke="currentColor" strokeOpacity="0.45" strokeWidth="1.3" />
        <path d="M8 16c.6-2.7 2.3-5.3 5-7" stroke="currentColor" strokeOpacity="0.45" strokeWidth="1.3" />
      </svg>
    </div>
  );
}

function SearchIcon({ className }: { className?: string }) {
  return <svg className={className} width="16" height="16" viewBox="0 0 24 24" fill="none"><circle cx="11" cy="11" r="7" stroke="currentColor" strokeWidth="1.5"/><path d="m20 20-3.5-3.5" stroke="currentColor" strokeWidth="1.5"/></svg>;
}
function ClockIcon() { return <svg width="12" height="12" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="8" stroke="currentColor" strokeWidth="1.5"/><path d="M12 8v5l3 2" stroke="currentColor" strokeWidth="1.5"/></svg>; }
function PinIcon() { return <svg width="12" height="12" viewBox="0 0 24 24" fill="none"><path d="M12 21s6-5.8 6-10a6 6 0 1 0-12 0c0 4.2 6 10 6 10Z" stroke="currentColor" strokeWidth="1.5"/><circle cx="12" cy="11" r="2.5" stroke="currentColor" strokeWidth="1.5"/></svg>; }
function CardIcon() { return <svg width="12" height="12" viewBox="0 0 24 24" fill="none"><rect x="3" y="6" width="18" height="12" rx="2" stroke="currentColor" strokeWidth="1.5"/><path d="M3 10h18" stroke="currentColor" strokeWidth="1.5"/></svg>; }
function ShareIcon() { return <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 16V3m-4 4 4-4 4 4M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6" /></svg>; }
function SunIcon() { return <svg width="18" height="18" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="4.5" stroke="currentColor" strokeWidth="1.5"/><path d="M12 2v2.5M12 19.5V22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M2 12h2.5M19.5 12H22M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8" stroke="currentColor" strokeWidth="1.5"/></svg>; }
function MoonIcon() { return <svg width="18" height="18" viewBox="0 0 24 24" fill="none"><path d="M20 14.2A8 8 0 1 1 9.8 4a7 7 0 1 0 10.2 10.2Z" stroke="currentColor" strokeWidth="1.5"/></svg>; }
