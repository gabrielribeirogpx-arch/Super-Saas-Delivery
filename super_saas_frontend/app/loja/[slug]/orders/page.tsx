import { redirect } from "next/navigation";

export default async function OrdersPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  redirect(`/account/orders?tenant=${encodeURIComponent(slug)}`);
}
