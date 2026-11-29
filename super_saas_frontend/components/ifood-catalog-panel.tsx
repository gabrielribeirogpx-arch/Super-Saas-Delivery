"use client";

import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { BookOpen, ChevronDown, Plus } from "lucide-react";

import { RequestErrorState } from "@/components/request-error-state";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

const endpoint = "/api/admin/store/integrations/ifood/catalog";
const input = "w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm";
const surface = "space-y-3 rounded-xl border border-slate-200 bg-white p-4";
const channels = [
  ["DEFAULT", "Delivery"], ["WHITELABEL", "Cardápio digital"], ["INDOOR", "Consumo local"],
];
const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

type Catalog = { catalogId: string; context: string[]; status: string };
type Category = { id: string; name: string; status: string; template?: string };
type Product = { id: string; name: string; description?: string };
type Item = { id: string; name?: string; productId?: string; product?: Product; price?: { value: number }; status?: string };
type Listing = Item | { item: Item; products?: Product[] };
type DraftOption = { id: string; product_id: string };
type DraftGroup = { id: string; options: DraftOption[] };

function field(form: FormData, name: string) {
  return String(form.get(name) ?? "").trim();
}
function optionIds() {
  return { id: crypto.randomUUID(), product_id: crypto.randomUUID() };
}
function Availability({ name, value = "AVAILABLE" }: { name: string; value?: string }) {
  return <select className={input} name={name} defaultValue={value === "UNAVAILABLE" ? value : "AVAILABLE"}>
    <option value="AVAILABLE">Disponível</option><option value="UNAVAILABLE">Pausado</option>
  </select>;
}

function CategoryForm({ path, category, refresh }: { path: string; category?: Category; refresh: () => Promise<unknown> }) {
  const [notice, setNotice] = useState("");
  const save = useMutation({
    mutationFn: (form: FormData) => api.post(path, {
      id: category?.id, name: field(form, "name"), status: field(form, "status"),
    }),
    onSuccess: async () => { await refresh(); setNotice("Categoria salva no iFood."); },
  });
  return <form className={surface} onSubmit={(event) => {
    event.preventDefault(); setNotice(""); save.mutate(new FormData(event.currentTarget));
  }}>
    <h4 className="font-semibold">{category ? "Editar categoria" : "Nova categoria"}</h4>
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="grid gap-1">Nome<input className={input} name="name" defaultValue={category?.name} required maxLength={120} /></label>
      <label className="grid gap-1">Disponibilidade<Availability name="status" value={category?.status} /></label>
    </div>
    <Button size="sm" disabled={save.isPending}>{save.isPending ? "Salvando…" : "Salvar categoria"}</Button>
    {save.isError && <RequestErrorState error={save.error} />}
    {notice && <p role="status">{notice}</p>}
  </form>;
}

function NewItem({ category, refresh }: { category: Category; refresh: () => Promise<unknown> }) {
  const [ids, setIds] = useState(optionIds);
  const [groups, setGroups] = useState<DraftGroup[]>([]);
  const [notice, setNotice] = useState("");
  const save = useMutation({
    mutationFn: (form: FormData) => api.put(endpoint + "/items", {
      ...ids, category_id: category.id, name: field(form, "name"), description: field(form, "description"),
      price: field(form, "price"), status: field(form, "status"),
      groups: groups.map((group) => ({
        id: group.id, name: field(form, group.id + "-name"),
        minimum: Number(field(form, group.id + "-min")), maximum: Number(field(form, group.id + "-max")),
        options: group.options.map((option) => ({
          ...option, name: field(form, option.id + "-name"), price: field(form, option.id + "-price"),
        })),
      })),
      channels: channels.flatMap(([catalogContext]) => {
        const price = field(form, catalogContext + "-price");
        return price === "" ? [] : [{ catalogContext, price, status: field(form, catalogContext + "-status") }];
      }),
    }),
    onSuccess: async () => {
      setIds(optionIds()); setGroups([]); setNotice("Item salvo no iFood."); await refresh();
    },
  });
  return <details className={surface}>
    <summary className="cursor-pointer font-semibold">Novo item</summary>
    <form key={ids.id} className="space-y-4" onSubmit={(event: FormEvent<HTMLFormElement>) => {
      event.preventDefault(); setNotice(""); save.mutate(new FormData(event.currentTarget));
    }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="grid gap-1">Nome<input className={input} name="name" required maxLength={120} /></label>
        <label className="grid gap-1">Preço (R$)<input className={input} name="price" type="number" min="0" step="0.01" required /></label>
        <label className="grid gap-1 sm:col-span-2">Descrição<textarea className={input} name="description" maxLength={1000} /></label>
        <label className="grid gap-1">Disponibilidade<Availability name="status" /></label>
      </div>
      {groups.map((group) => <fieldset key={group.id} className={surface}>
        <legend className="font-medium">Grupo de complementos</legend>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="grid gap-1">Nome do grupo<input className={input} name={group.id + "-name"} required maxLength={120} /></label>
          <label className="grid gap-1">Mínimo<input className={input} name={group.id + "-min"} type="number" min="0" defaultValue="0" required /></label>
          <label className="grid gap-1">Máximo<input className={input} name={group.id + "-max"} type="number" min="1" max={group.options.length} defaultValue="1" required /></label>
        </div>
        {group.options.map((option) => <div key={option.id} className="grid gap-2 sm:grid-cols-2">
          <label className="grid gap-1">Opção<input className={input} name={option.id + "-name"} required maxLength={120} /></label>
          <label className="grid gap-1">Preço adicional (R$)<input className={input} name={option.id + "-price"} type="number" min="0" step="0.01" defaultValue="0" required /></label>
        </div>)}
        <div className="flex flex-wrap gap-2">
          <Button type="button" size="sm" variant="outline" onClick={() => setGroups(groups.map((item) => item.id === group.id
            ? { ...item, options: [...item.options, optionIds()] } : item))}>Adicionar opção</Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => setGroups(groups.filter((item) => item.id !== group.id))}>Remover grupo</Button>
        </div>
      </fieldset>)}
      <Button type="button" size="sm" variant="outline" onClick={() => setGroups([
        ...groups, { id: crypto.randomUUID(), options: [optionIds()] },
      ])}><Plus className="size-4" aria-hidden="true" /> Grupo de complementos</Button>
      <details className={surface}>
        <summary className="cursor-pointer font-medium">Preços e disponibilidade por canal</summary>
        <p className="text-slate-600">Preencha o preço para aplicar a configuração específica do canal.</p>
        {channels.map(([channel, label]) => <div key={channel} className="grid gap-2 sm:grid-cols-2">
          <label className="grid gap-1">{label} · preço (R$)<input className={input} name={channel + "-price"} type="number" min="0" step="0.01" /></label>
          <label className="grid gap-1">{label} · disponibilidade<Availability name={channel + "-status"} /></label>
        </div>)}
      </details>
      <Button size="sm" disabled={save.isPending}>{save.isPending ? "Publicando…" : "Publicar item no iFood"}</Button>
      {save.isError && <RequestErrorState error={save.error} />}
    </form>
    {notice && <p role="status">{notice}</p>}
  </details>;
}

function CatalogItem({ listing, scope, refresh }: { listing: Listing; scope: string; refresh: () => Promise<unknown> }) {
  const item = "item" in listing ? listing.item : listing;
  const product = "item" in listing
    ? listing.products?.find(({ id }) => id === item.productId) ?? listing.products?.[0]
    : item.product;
  const path = endpoint + "/items/" + item.id;
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [notice, setNotice] = useState("");
  const details = useQuery({ queryKey: [path, scope], enabled: detailsOpen, queryFn: () => api.get<{ item?: Item; products?: Product[]; optionGroups?: { id: string; name: string }[] }>(path) });
  const save = useMutation({
    mutationFn: ({ form, kind }: { form: FormData; kind: "price" | "status" }) =>
      api.patch(path + "/" + kind, { [kind]: field(form, kind), channel: field(form, "channel") || null }),
    onSuccess: async () => {
      await refresh();
      if (detailsOpen) await details.refetch();
      setNotice("Alteração enviada ao iFood.");
    },
  });
  function change(event: FormEvent<HTMLFormElement>, kind: "price" | "status") {
    event.preventDefault(); setNotice(""); save.mutate({ form: new FormData(event.currentTarget), kind });
  }

  return <details className={surface} onToggle={(event) => setDetailsOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer font-medium">
      {item.name || product?.name || item.id}
      {typeof item.price?.value === "number" && <span className="ml-3 text-slate-600">{money.format(item.price.value)}</span>}
      {item.status && <span className="ml-3 text-slate-600">{item.status === "AVAILABLE" ? "Disponível" : "Pausado"}</span>}
    </summary>
    {details.isFetching && <p role="status">Consultando item…</p>}
    {details.isError && <RequestErrorState error={details.error} />}
    {(product?.description || details.data?.products?.[0]?.description) && <p>{product?.description || details.data?.products?.[0]?.description}</p>}
    {!!details.data?.optionGroups?.length && <p>Complementos · {details.data.optionGroups.map(({ name }) => name).join(", ")}</p>}
    <div className="grid gap-3 lg:grid-cols-2">
      {(["price", "status"] as const).map((kind) => <form className="space-y-2" key={kind} onSubmit={(event) => change(event, kind)}>
        <label className="grid gap-1">Canal<select className={input} name="channel"><option value="">Padrão do item</option>
          {channels.map(([channel, label]) => <option key={channel} value={channel}>{label}</option>)}
        </select></label>
        {kind === "price"
          ? <label className="grid gap-1">Preço (R$)<input className={input} name="price" type="number" step="0.01" min="0" defaultValue={item.price?.value} required /></label>
          : <label className="grid gap-1">Disponibilidade<Availability name="status" value={item.status} /></label>}
        <Button size="sm" variant="outline" disabled={save.isPending}>{kind === "price" ? "Atualizar preço" : "Atualizar disponibilidade"}</Button>
      </form>)}
    </div>
    {save.isError && <RequestErrorState error={save.error} />}
    {notice && <p role="status">{notice}</p>}
  </details>;
}

function CatalogManager({ scope }: { scope: string }) {
  const [selected, setSelected] = useState("");
  const catalogPath = endpoint + "/catalogs";
  const [catalogSelection, selectCatalog] = useState("");
  const catalogs = useQuery({ queryKey: [catalogPath, scope], queryFn: () => api.get<Catalog[]>(catalogPath) });
  const catalogId = catalogs.data?.find((catalog) => catalog.catalogId === catalogSelection)?.catalogId
    ?? catalogs.data?.find((catalog) => catalog.context?.includes("DEFAULT"))?.catalogId
    ?? catalogs.data?.[0]?.catalogId;
  const categoryPath = catalogId ? catalogPath + "/" + encodeURIComponent(catalogId) + "/categories" : "";
  const categories = useQuery({
    queryKey: [categoryPath, scope], enabled: Boolean(categoryPath), queryFn: () => api.get<Category[]>(categoryPath),
  });
  const category = categories.data?.find(({ id }) => id === selected);
  const itemPath = endpoint + "/categories/" + selected + "/items";
  const items = useQuery({ queryKey: [itemPath, scope], enabled: Boolean(category), queryFn: () => api.get<Listing[]>(itemPath) });
  return <div className="space-y-4 border-t border-slate-200 p-4">
    {(catalogs.isPending || (categoryPath && categories.isPending)) && <p role="status">Consultando cardápio do iFood…</p>}
    {catalogs.isError && <RequestErrorState error={catalogs.error} />}
    {categories.isError && <RequestErrorState error={categories.error} />}
    {catalogs.isSuccess && <div className={surface}>
      <h4 className="font-semibold">Catálogos da loja</h4>
      {!catalogs.data.length && <p>Nenhum catálogo disponível no iFood.</p>}
      {catalogId && <label className="grid max-w-lg gap-1">Catálogo<select className={input} value={catalogId} onChange={(event) => {
        selectCatalog(event.target.value);
        setSelected("");
      }}>
        {catalogs.data.map((catalog) => <option key={catalog.catalogId} value={catalog.catalogId}>
          {(catalog.context ?? []).map((context) => channels.find(([key]) => key === context)?.[1] ?? context).join(", ") || catalog.catalogId}
          {" · "}{catalog.status === "AVAILABLE" ? "Disponível" : catalog.status}
        </option>)}
      </select></label>}
    </div>}
    {categories.isSuccess && <>
      <CategoryForm key={catalogId} path={categoryPath} refresh={() => categories.refetch()} />
      <label className="grid max-w-lg gap-1">Categoria<select className={input} value={selected} onChange={(event) => setSelected(event.target.value)}>
        <option value="">Selecione uma categoria</option>
        {categories.data.map(({ id, name }) => <option value={id} key={id}>{name}</option>)}
      </select></label>
    </>}
    {category && <>
      {(!category.template || category.template === "DEFAULT") && <>
        <CategoryForm key={"category-" + category.id} path={categoryPath} category={category} refresh={() => categories.refetch()} />
        <NewItem key={"item-" + category.id} category={category} refresh={() => items.refetch()} />
      </>}
      <h4 className="font-semibold">Itens da categoria</h4>
      {items.isPending && <p role="status">Consultando itens…</p>}
      {items.isError && <RequestErrorState error={items.error} />}
      {items.data?.length === 0 && <p>Nenhum item nesta categoria.</p>}
      {items.data?.map((listing) => <CatalogItem key={"item" in listing ? listing.item.id : listing.id} listing={listing} scope={scope} refresh={() => items.refetch()} />)}
    </>}
  </div>;
}

export function IFoodCatalogPanel({ tenantId, merchantId }: { tenantId: number; merchantId: string }) {
  const [open, setOpen] = useState(false);
  return <section className="overflow-hidden rounded-2xl border border-slate-200 bg-slate-50 text-sm">
    <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
      className="flex w-full items-center gap-3 p-4 text-left hover:bg-red-50/60 sm:p-5">
      <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-red-100 text-red-700">
        <BookOpen className="size-5" aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-base font-semibold text-slate-950">Cardápio iFood</span>
        <span className="block text-slate-600">Categorias, produtos, complementos e preços</span>
      </span>
      <ChevronDown className={`size-5 shrink-0 text-slate-500 ${open ? "rotate-180" : ""}`} aria-hidden="true" />
    </button>
    {open && <CatalogManager scope={`${tenantId}-${merchantId}`} />}
  </section>;
}
