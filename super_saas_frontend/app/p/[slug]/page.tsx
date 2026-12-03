"use client";

import { useParams } from "next/navigation";

import { useQuery } from "@tanstack/react-query";

import { StorefrontMenuContent } from "@/components/storefront/StorefrontMenuContent";
import { PublicMenuResponse } from "@/components/storefront/types";
import { apiFetch } from "@/lib/api";
import { LoadingExperience } from "@/components/ui/loading-experience";

export default function PublicPreviewPage() {
  const { slug } = useParams<{ slug: string }>();

  const menuQuery = useQuery({
    queryKey: ["public-menu-preview", slug],
    queryFn: async () => {
      const response = await apiFetch(`/public/menu?slug=${encodeURIComponent(slug)}`, {
        credentials: "include",
      });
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

  return <StorefrontMenuContent menu={menuQuery.data} enableCart={false} />;
}
