"use client";

import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { BookOpen, ChevronDown, Plus } from "lucide-react";

import { RequestErrorState } from "@/components/request-error-state";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";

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
async function uploadPhoto(form: FormData, name: string) {
  const file = form.get(name);
  if (!(file instanceof File) || !file.size) return undefined;
  if (!["image/png", "image/jpeg"].includes(file.type) || file.size > 5 * 1024 * 1024) {
    throw new ApiError("Escolha uma foto JPG ou PNG de até 5 MB.", 422, null);
  }
  const image = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
  return (await api.post<{ image_path: string }>(endpoint + "/image", { image })).image_path;
}

function PhotoInput({ name, label }: { name: string; label: string }) {
  return <label className="grid gap-1">{label}
    <input className={input} name={name} type="file" accept="image/jpeg,image/png" />
  </label>;
}

async function groupPayload(groups: DraftGroup[], form: FormData) {
  const payload = [];
  for (const group of groups) {
    const options = [];
    for (const option of group.options) {
      options.push({
        ...option, name: field(form, option.id + "-name"), price: field(form, option.id + "-price"),
        status: field(form, option.id + "-status"), image_path: await uploadPhoto(form, option.id + "-photo"),
      });
    }
    payload.push({
      id: group.id, name: field(form, group.id + "-name"),
      minimum: Number(field(form, group.id + "-min")), maximum: Number(field(form, group.id + "-max")), options,
    });
  }
  return payload;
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

function GroupFields({ groups, setGroups }: { groups: DraftGroup[]; setGroups: (groups: DraftGroup[]) => void }) {
  return <>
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
          <label className="grid gap-1">Disponibilidade da opção<Availability name={option.id + "-status"} /></label>
          <PhotoInput name={option.id + "-photo"} label="Foto do complemento" />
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
  </>;
}

function NewItem({ category, refresh }: { category: Category; refresh: () => Promise<unknown> }) {
  const [ids, setIds] = useState(optionIds);
  const [groups, setGroups] = useState<DraftGroup[]>([]);
  const [notice, setNotice] = useState("");
  const save = useMutation({
    mutationFn: async (form: FormData) => api.put(endpoint + "/items", {
      ...ids, category_id: category.id, name: field(form, "name"), description: field(form, "description"),
      price: field(form, "price"), status: field(form, "status"),
      image_path: await uploadPhoto(form, "photo"), groups: await groupPayload(groups, form),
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
        <PhotoInput name="photo" label="Foto do produto" />
      </div>
      <GroupFields groups={groups} setGroups={setGroups} />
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

type RemoteOption = { id: string; productId: string; price?: { value: number }; status?: string };
type FlatItem = {
  item?: Item; products?: Product[]; options?: RemoteOption[];
  optionGroups?: { id: string; name: string; optionIds?: string[] }[];
};

function ProductEditor({ itemPath, product, option, refresh }: {
  itemPath: string; product: Product; option?: RemoteOption; refresh: () => Promise<void>;
}) {
  const [notice, setNotice] = useState("");
  const save = useMutation({
    mutationFn: async ({ form, action }: { form: FormData; action: string }) => {
      if (action === "product") {
        return api.put(itemPath + "/products/" + product.id, {
          name: field(form, "name"), image_path: await uploadPhoto(form, "photo"),
        });
      }
      return api.patch(endpoint + "/options/" + option?.id + "/" + action, {
        [action]: field(form, action),
      });
    },
    onSuccess: async () => { await refresh(); setNotice("Alteração enviada ao iFood."); },
  });

  function submit(event: FormEvent<HTMLFormElement>, action: string) {
    event.preventDefault();
    setNotice("");
    save.mutate({ form: new FormData(event.currentTarget), action });
  }

  return <details className="space-y-3 rounded-lg border border-slate-200 p-3">
    <summary className="cursor-pointer font-medium">{option ? product.name : "Editar nome e foto do item"}</summary>
    <form className="space-y-2" onSubmit={(event) => submit(event, "product")}>
      <label className="grid gap-1">Nome<input className={input} name="name" defaultValue={product.name} required maxLength={120} /></label>
      <PhotoInput name="photo" label="Trocar foto" />
      <Button size="sm" variant="outline" disabled={save.isPending}>Salvar nome e foto</Button>
    </form>
    {option && <div className="grid gap-3 sm:grid-cols-2">
      <form className="space-y-2" onSubmit={(event) => submit(event, "price")}>
        <label className="grid gap-1">Preço adicional (R$)<input className={input} name="price" type="number" min="0" step="0.01" defaultValue={option.price?.value} required /></label>
        <Button size="sm" variant="outline" disabled={save.isPending}>Atualizar preço do complemento</Button>
      </form>
      <form className="space-y-2" onSubmit={(event) => submit(event, "status")}>
        <label className="grid gap-1">Disponibilidade<Availability name="status" value={option.status} /></label>
        <Button size="sm" variant="outline" disabled={save.isPending}>Atualizar status do complemento</Button>
      </form>
    </div>}
    {save.isError && <RequestErrorState error={save.error} />}
    {notice && <p role="status">{notice}</p>}
  </details>;
}

function AddGroups({ path, refresh }: { path: string; refresh: () => Promise<void> }) {
  const [groups, setGroups] = useState<DraftGroup[]>([]);
  const save = useMutation({
    mutationFn: async (form: FormData) => api.put(path + "/groups", await groupPayload(groups, form)),
    onSuccess: async () => { setGroups([]); await refresh(); },
  });
  return <details className="space-y-3 rounded-lg border border-slate-200 p-3">
    <summary className="cursor-pointer font-medium">Cadastrar grupos de complementos</summary>
    <form className="space-y-3" onSubmit={(event) => {
      event.preventDefault(); save.mutate(new FormData(event.currentTarget));
    }}>
      <GroupFields groups={groups} setGroups={setGroups} />
      {groups.length > 0 && <Button size="sm" disabled={save.isPending}>Salvar grupos no iFood</Button>}
    </form>
    {save.isError && <RequestErrorState error={save.error} />}
    {save.isSuccess && <p role="status">Grupos enviados ao iFood.</p>}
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
  const details = useQuery({ queryKey: [path, scope], enabled: detailsOpen, queryFn: () => api.get<FlatItem>(path) });
  const save = useMutation({
    mutationFn: ({ form, kind }: { form: FormData; kind: "price" | "status" }) =>
      api.patch(path + "/" + kind, { [kind]: field(form, kind), channel: field(form, "channel") || null }),
    onSuccess: async () => {
      await refresh();
      if (detailsOpen) await details.refetch();
      setNotice("Alteração enviada ao iFood.");
    },
  });
  const flat = details.data;
  const primaryId = flat?.item?.productId;
  const candidates = flat?.products?.filter(({ id }) => primaryId
    ? id === primaryId : !flat?.options?.some((option) => option.productId === id));
  const primary = candidates?.length === 1 ? candidates[0] : undefined;
  async function refreshDetails() {
    await refresh();
    await details.refetch();
  }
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
    {primary && <ProductEditor itemPath={path} product={primary} refresh={refreshDetails} />}
    {primary && <AddGroups path={path} refresh={refreshDetails} />}
    {flat?.optionGroups?.map((group) => <section key={group.id} className="space-y-2">
      <h5 className="font-semibold">{group.name}</h5>
      {group.optionIds?.map((id) => {
        const option = flat.options?.find((entry) => entry.id === id);
        const product = flat.products?.find((entry) => entry.id === option?.productId);
        return product && option && <ProductEditor key={id} itemPath={path} product={product} option={option} refresh={refreshDetails} />;
      })}
    </section>)}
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
    <div className="space-y-2 border-t border-slate-200 pt-3">
      {(flat?.item?.status ?? item.status) === "AVAILABLE" && <Button type="button" size="sm" variant="outline"
        disabled={save.isPending} onClick={() => {
          setNotice("");
          const form = new FormData();
          form.set("status", "UNAVAILABLE");
          save.mutate({ form, kind: "status" });
        }}>Pausar item no iFood</Button>}
      <p className="text-xs text-slate-600">Para excluir este item definitivamente, use o Cardápio no Portal do Parceiro.</p>
    </div>
    {save.isError && <RequestErrorState error={save.error} />}
    {notice && <p role="status">{notice}</p>}
  </details>;
}

type Batch = { batchId?: string; batchStatus?: string; status?: string; failureCount?: number; results?: { resourceId: string; result: string }[] };

function BatchEditor({ listings, scope, refresh }: { listings: Listing[]; scope: string; refresh: () => Promise<unknown> }) {
  const [selected, setSelected] = useState<string[]>([]);
  const [kind, setKind] = useState<"price" | "status">("price");
  const items = listings.map((listing) => "item" in listing ? listing.item : listing);
  const batch = useMutation({
    mutationFn: (form: FormData) => api.patch<Batch>(endpoint + "/batches/" + kind, items
      .filter((item) => selected.includes(item.id))
      .map((item) => kind === "price"
        ? { product_id: item.productId || item.product?.id, price: field(form, item.id) }
        : { product_id: item.productId || item.product?.id, status: field(form, item.id) })),
  });
  const id = batch.data?.batchId;
  const progress = useQuery({
    queryKey: ["ifood-catalog-batch", scope, id], enabled: Boolean(id),
    queryFn: () => api.get<Batch>(endpoint + "/batches/" + id),
    refetchInterval: (query) => {
      const status = query.state.data?.batchStatus ?? query.state.data?.status;
      return status === "COMPLETED" || status === "FAILED" ? false : 2000;
    },
  });
  const status = progress.data?.batchStatus ?? progress.data?.status;
  const pending = batch.isPending || Boolean(id && status !== "COMPLETED" && status !== "FAILED");
  const error = batch.error ?? progress.error;
  return <details className={surface}>
    <summary className="cursor-pointer font-semibold">Atualização em lote</summary>
    <form className="space-y-3" onSubmit={(event) => {
      event.preventDefault(); batch.mutate(new FormData(event.currentTarget));
    }}>
      <label className="grid gap-1">Alteração<select className={input} value={kind} disabled={pending} onChange={(event) => {
        setKind(event.target.value === "price" ? "price" : "status"); setSelected([]); batch.reset();
      }}>
        <option value="price">Preços</option><option value="status">Disponibilidade</option>
      </select></label>
      <p className="text-slate-600">Selecione pelo menos dois itens da categoria.</p>
      {items.map((item) => <div key={item.id} className="grid gap-2 sm:grid-cols-2">
        <label className="flex min-w-0 items-center gap-2">
          <input type="checkbox" checked={selected.includes(item.id)} disabled={pending || !(item.productId || item.product?.id)}
            onChange={(event) => setSelected(event.target.checked ? [...selected, item.id] : selected.filter((id) => id !== item.id))} />
          <span>{item.name || item.product?.name || item.id}</span>
        </label>
        {selected.includes(item.id) && (kind === "price"
          ? <label className="grid gap-1">Novo preço (R$)<input className={input} name={item.id} type="number" min="0" step="0.01" defaultValue={item.price?.value} required /></label>
          : <label className="grid gap-1">Novo status<Availability name={item.id} value={item.status} /></label>)}
      </div>)}
      <Button size="sm" disabled={pending || selected.length < 2}>Enviar alterações em lote</Button>
    </form>
    {id && <p role="status">{status === "COMPLETED"
      ? `Lote concluído. Falhas: ${progress.data?.failureCount ?? progress.data?.results?.filter((row) => row.result !== "SUCCESS").length ?? "não informado"}.`
      : status === "FAILED" ? "O iFood informou que o lote falhou." : "Lote em processamento no iFood."}</p>}
    {batch.isSuccess && !id && <p role="status">Alterações enviadas. Consulte os itens para conferir o resultado.</p>}
    {(status === "COMPLETED" || (batch.isSuccess && !id)) && <Button type="button" size="sm" variant="outline"
      onClick={() => void refresh()}>Atualizar itens</Button>}
    {error instanceof ApiError
      ? <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-red-700">{error.message}</p>
      : error && <RequestErrorState error={error} />}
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
  const items = useQuery({
    queryKey: [itemPath, scope], enabled: Boolean(category),
    queryFn: async () => {
      const result = await api.get<Listing[]>(itemPath);
      if (!Array.isArray(result)) {
        throw new ApiError("O iFood retornou uma lista de itens inválida.", 502);
      }
      return result;
    },
  });
  const [deletionNotice, setDeletionNotice] = useState("");
  const removeCategory = useMutation({
    mutationFn: (categoryId: string) => api.delete(endpoint + "/categories/" + categoryId),
    onSuccess: async (_, categoryId) => {
      setSelected((current) => current === categoryId ? "" : current);
      setDeletionNotice("Categoria excluída do iFood.");
      await categories.refetch();
    },
  });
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
    {deletionNotice && <p role="status">{deletionNotice}</p>}
    {removeCategory.error && <p role="alert" className="text-red-700">
      {removeCategory.error instanceof ApiError ? removeCategory.error.message : "Não foi possível excluir a categoria."}
    </p>}
    {category && <>
      {(!category.template || category.template === "DEFAULT") && <>
        <CategoryForm key={"category-" + category.id} path={categoryPath} category={category} refresh={() => categories.refetch()} />
        <NewItem key={"item-" + category.id} category={category} refresh={() => items.refetch()} />
      </>}
      <h4 className="font-semibold">Itens da categoria</h4>
      {items.isPending && <p role="status">Consultando itens…</p>}
      {items.isError && <RequestErrorState error={items.error} />}
      {items.isSuccess && items.data.length === 0 && <div className="flex flex-wrap items-center gap-3">
        <p>Nenhum item nesta categoria.</p>
        <Button type="button" size="sm" variant="outline" className="text-red-700" disabled={removeCategory.isPending}
          onClick={() => {
            if (!window.confirm(`Excluir a categoria “${category.name}” do iFood?`)) return;
            setDeletionNotice("");
            removeCategory.mutate(category.id);
          }}>Excluir categoria</Button>
      </div>}
      {items.data && items.data.length > 1 && <BatchEditor key={selected} listings={items.data} scope={scope} refresh={() => items.refetch()} />}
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
