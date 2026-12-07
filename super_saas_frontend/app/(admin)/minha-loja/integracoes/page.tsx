"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { IntegrationCatalog } from "@/components/integration-catalog";
import { LoadingExperience } from "@/components/ui/loading-experience";
import { ifoodPath } from "@/hooks/use-ifood-integration";

function IntegrationsEntry() {
  const router = useRouter();
  const search = useSearchParams();
  const [showCatalog, setShowCatalog] = useState(false);

  useEffect(() => {
    const { search: query, hash } = window.location;
    if (query || hash) {
      setShowCatalog(false);
      router.replace(`${ifoodPath}${query}${hash}`);
    } else {
      setShowCatalog(true);
    }
  }, [router, search]);

  return showCatalog ? <IntegrationCatalog /> : <LoadingExperience label="Carregando integrações" compact />;
}

export default function IntegrationsPage() {
  return <Suspense fallback={<LoadingExperience label="Carregando integrações" compact />}><IntegrationsEntry /></Suspense>;
}
