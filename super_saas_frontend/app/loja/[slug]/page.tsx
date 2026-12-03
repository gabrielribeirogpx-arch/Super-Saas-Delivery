"use client";

import { useParams } from "next/navigation";

import { useQuery } from "@tanstack/react-query";
import { StorefrontMenuContent } from "@/components/storefront/StorefrontMenuContent";
import { PublicMenuResponse } from "@/components/storefront/types";
import { storefrontFetch } from "@/lib/storefrontApi";
import { LoadingExperience } from "@/components/ui/loading-experience";

export default function PublicStorePage() {
  const { slug } = useParams<{ slug: string }>();
  const menuQuery = useQuery({
    queryKey: ["public-menu", slug],
    queryFn: async () => {
      const response = await storefrontFetch(`/public/menu?slug=${encodeURIComponent(slug)}`, {
        cache: "no-store",
        credentials: "include",
      }, slug);
      if (!response.ok) {
        throw new Error("Falha ao carregar cardápio");
      }
      return (await response.json()) as PublicMenuResponse;
    },
  });

  if (menuQuery.isLoading) {
    return <LoadingExperience variant="storefront" label="Preparando o cardápio" />;
  }

  if (menuQuery.isError || !menuQuery.data) {
    return (
      <div className="p-6 text-sm text-red-600">
        Não foi possível carregar o cardápio.
      </div>
    );
  }

  return (
    <>
      <StorefrontMenuContent menu={menuQuery.data} enableCart />
    </>
  );
}
