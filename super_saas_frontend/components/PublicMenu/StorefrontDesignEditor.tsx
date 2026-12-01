import { useState } from "react";
import type { CategoryIconKey, PublicMenuResponse, StorefrontBanner, StorefrontDesign } from "@/components/storefront/types";
import { uploadStorefrontAsset } from "@/lib/storefrontUpload";
import { CategoryIcon, categoryIcons } from "./CategoryIcon";

export interface BannerCoupon {
  id: number;
  code: string;
  vip_only: boolean;
  valid_until: string | null;
  max_uses: number | null;
  uses_count: number;
}

interface Props {
  coupons: BannerCoupon[];
  couponError: boolean;
  design: StorefrontDesign;
  menu: PublicMenuResponse | null;
  tenantId: number | null;
  onChange: (design: StorefrontDesign) => void;
  onUploading: (uploading: boolean) => void;
}

const inputClass = "min-h-10 w-full rounded-lg border border-slate-300 bg-white px-2 text-sm";
const emptyBanner: StorefrontBanner = {
  name: "", image_url: "", image_only: true, title: "", subtitle: "", button_label: "",
  text_color: "#ffffff", button_color: "#c2410c", position: "left", overlay: 65, active: true, action: "none",
};

async function optimizeBannerImage(file: File, maxWidth: number): Promise<File> {
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 5 * 1024 * 1024) {
    throw new Error("Escolha uma imagem PNG, JPG ou WebP de até 5 MB.");
  }
  const bitmap = await createImageBitmap(file);
  try {
    const scale = Math.min(1, maxWidth / bitmap.width, maxWidth / bitmap.height);
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) return file;
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const optimized = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/webp", 0.85));
    return optimized?.type === "image/webp" && (scale < 1 || optimized.size < file.size)
      ? new File([optimized], "banner.webp", { type: optimized.type })
      : file;
  } finally {
    bitmap.close();
  }
}

export function StorefrontDesignEditor({ design, menu, tenantId, coupons, couponError, onChange, onUploading }: Props) {
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [iconQuery, setIconQuery] = useState("");
  const categories = menu?.categories ?? [];
  const products = [...categories.flatMap((category) => category.items), ...(menu?.items_without_category ?? [])];
  const { banners, category_icons } = design;
  const setBanners = (next: StorefrontBanner[]) => onChange({ ...design, banners: next });

  const update = (index: number, patch: Partial<StorefrontBanner>) => {
    setBanners(banners.map((banner, current) => current === index ? { ...banner, ...patch } : banner));
  };

  const move = (index: number, offset: number) => {
    const next = [...banners];
    [next[index], next[index + offset]] = [next[index + offset], next[index]];
    setBanners(next);
  };

  const upload = async (index: number, field: "image_url" | "desktop_image_url", file?: File) => {
    if (!file || !tenantId) return;
    setError("");
    setUploading(true);
    onUploading(true);
    try {
      const image = await optimizeBannerImage(file, field === "image_url" ? 960 : 1600);
      update(index, { [field]: await uploadStorefrontAsset(image, tenantId, "banner") });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Falha no envio da imagem.");
    } finally {
      setUploading(false);
      onUploading(false);
    }
  };

  return (
    <fieldset disabled={uploading} className="space-y-6">
      <section aria-labelledby="banner-editor-title" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="banner-editor-title" className="font-semibold">Banners promocionais</h2>
          <button type="button" className="rounded-lg border px-3 py-2 text-sm font-semibold" disabled={banners.length >= 20} onClick={() => setBanners([...banners, { ...emptyBanner }])}>Adicionar banner</button>
        </div>
        <p className="text-xs text-slate-600">Use PNG, JPG ou WebP de até 5 MB. Proporção recomendada de 3:1.</p>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        {banners.map((banner, index) => (
          <details key={index} className="rounded-xl border border-slate-200 bg-white p-3">
            <summary className="cursor-pointer font-medium">{banner.name || `Banner ${index + 1}`} · {banner.active ? "Ativo" : "Inativo"}</summary>
            <div className="mt-3 grid gap-3 text-sm">
              <label>Nome interno<input className={inputClass} maxLength={100} value={banner.name} onChange={(event) => update(index, { name: event.target.value })} /></label>
              <label><input type="checkbox" checked={banner.active} onChange={(event) => update(index, { active: event.target.checked })} /> Ativo</label>
              <label><input type="checkbox" checked={banner.image_only} onChange={(event) => update(index, { image_only: event.target.checked })} /> Exibir apenas a imagem</label>
              {(["image_url", "desktop_image_url"] as const).map((field) => (
                <div key={field}>
                  <label className="grid gap-1">{field === "image_url" ? "Imagem principal" : "Imagem para desktop (opcional)"}
                    <input className={inputClass} type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => {
                      void upload(index, field, event.currentTarget.files?.[0]);
                      event.currentTarget.value = "";
                    }} />
                  </label>
                  {banner[field] && <img src={banner[field]} alt="Prévia do banner" className="mt-2 max-h-28 w-full rounded-lg object-contain" />}
                  {field === "desktop_image_url" && banner[field] && <button type="button" className="underline" onClick={() => update(index, { desktop_image_url: null })}>Remover imagem para desktop</button>}
                </div>
              ))}
              {!banner.image_only && <>
                <label>Título<input className={inputClass} maxLength={100} value={banner.title} onChange={(event) => update(index, { title: event.target.value })} /></label>
                <label>Subtítulo<input className={inputClass} maxLength={200} value={banner.subtitle} onChange={(event) => update(index, { subtitle: event.target.value })} /></label>
                <div className="flex flex-wrap gap-3">
                  <label>Cor do texto <input type="color" value={banner.text_color} onChange={(event) => update(index, { text_color: event.target.value })} /></label>
                  <label>Cor do botão <input type="color" value={banner.button_color} onChange={(event) => update(index, { button_color: event.target.value })} /></label>
                </div>
                <label>Alinhamento<select className={inputClass} value={banner.position} onChange={(event) => update(index, { position: event.target.value as StorefrontBanner["position"] })}>
                  <option value="left">Esquerda</option><option value="center">Centro</option><option value="right">Direita</option>
                </select></label>
                <label>Sobreposição · {banner.overlay}%<input className="block w-full" type="range" min={0} max={100} value={banner.overlay} onChange={(event) => update(index, { overlay: Number(event.target.value) })} /></label>
              </>}
              <label>Destino<select className={inputClass} value={banner.action} onChange={(event) => update(index, { action: event.target.value as StorefrontBanner["action"], target_id: null, external_url: null })}>
                <option value="none">Sem ação</option><option value="product">Produto</option><option value="category">Categoria</option><option value="coupon">Cupom de promoção</option><option value="menu">Cardápio</option><option value="external">Link externo</option>
              </select></label>
              {banner.action !== "none" && <label>Texto da ação<input className={inputClass} maxLength={40} value={banner.button_label} onChange={(event) => update(index, { button_label: event.target.value })} /></label>}
              {(banner.action === "product" || banner.action === "category") && <label>Selecionar destino<select className={inputClass} value={banner.target_id ?? ""} onChange={(event) => update(index, { target_id: Number(event.target.value) || null })}>
                <option value="">Selecione</option>{(banner.action === "product" ? products : categories).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select></label>}
              {banner.action === "coupon" && <>
                <label>Cupom<select className={inputClass} value={banner.target_id ?? ""} onChange={(event) => update(index, { target_id: Number(event.target.value) || null })}>
                  <option value="">Selecione</option>
                  {banner.target_id && !coupons.some((coupon) => coupon.id === banner.target_id) && <option value={banner.target_id}>Cupom indisponível</option>}
                  {coupons.map((coupon) => <option key={coupon.id} value={coupon.id}>{coupon.code}</option>)}
                </select></label>
                {couponError && <p role="status">Não foi possível consultar os cupons da loja.</p>}
              </>}
              {banner.action === "external" && <label>Link<input type="url" className={inputClass} value={banner.external_url ?? ""} onChange={(event) => update(index, { external_url: event.target.value || null })} /></label>}
              <div className="grid grid-cols-2 gap-2">
                <label>Início<input type="date" className={inputClass} value={banner.starts_on ?? ""} onChange={(event) => update(index, { starts_on: event.target.value || null })} /></label>
                <label>Fim<input type="date" className={inputClass} value={banner.ends_on ?? ""} onChange={(event) => update(index, { ends_on: event.target.value || null })} /></label>
              </div>
              <div className="flex flex-wrap gap-3">
                <button type="button" disabled={!index} className="underline disabled:opacity-40" onClick={() => move(index, -1)}>Subir</button>
                <button type="button" disabled={index === banners.length - 1} className="underline disabled:opacity-40" onClick={() => move(index, 1)}>Descer</button>
                <button type="button" className="text-red-700 underline" onClick={() => setBanners(banners.filter((_, current) => current !== index))}>Excluir banner</button>
              </div>
            </div>
          </details>
        ))}
        {uploading && <p role="status" className="text-sm">Enviando imagem…</p>}
      </section>
      <section aria-labelledby="category-icons-title" className="space-y-3">
        <h2 id="category-icons-title" className="font-semibold">Ícones das categorias</h2>
        {categories.length > 0 && <label className="block text-sm">Buscar ícone<input type="search" className={inputClass} value={iconQuery} onChange={(event) => setIconQuery(event.target.value)} /></label>}
        {categories.map((category) => (
          <label key={category.id} className="grid grid-cols-[auto_1fr] items-center gap-2 text-sm">
            <CategoryIcon name={category.name} selected={category_icons[category.id]} />
            <span>{category.name}</span>
            <select className={`${inputClass} col-span-2`} value={category_icons[category.id] ?? ""} onChange={(event) => {
              const next = { ...category_icons };
              if (event.target.value) next[category.id] = event.target.value as CategoryIconKey;
              else delete next[category.id];
              onChange({ ...design, category_icons: next });
            }}>
              <option value="">Automático</option>
              {Object.entries(categoryIcons).filter(([key, icon]) => key === category_icons[category.id] || icon.label.toLowerCase().includes(iconQuery.toLowerCase())).map(([key, icon]) => <option key={key} value={key}>{icon.label}</option>)}
            </select>
          </label>
        ))}
      </section>
    </fieldset>
  );
}
