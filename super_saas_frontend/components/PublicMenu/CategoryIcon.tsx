import { CakeSlice, Coffee, CookingPot, LayoutGrid, Pizza, Sandwich, Utensils } from "lucide-react";

import type { CategoryIconKey } from "@/components/storefront/types";

export const categoryIcons = {
  burger: { label: "Lanches", icon: Sandwich },
  meal: { label: "Pratos", icon: CookingPot },
  drink: { label: "Bebidas", icon: Coffee },
  pizza: { label: "Pizza", icon: Pizza },
  dessert: { label: "Sobremesas", icon: CakeSlice },
  generic: { label: "Talheres", icon: Utensils },
};

export function CategoryIcon({ name, selected }: { name: string; selected?: CategoryIconKey }) {
  const label = name.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const key = selected ?? (/burger|lanche|sanduiche/.test(label) ? "burger"
    : /bebida|cafe|suco/.test(label) ? "drink"
    : /prato|refeicao|marmita/.test(label) ? "meal"
    : /pizza/.test(label) ? "pizza"
    : /sobremesa|doce/.test(label) ? "dessert"
    : "generic");
  const Icon = label === "todos" && !selected ? LayoutGrid : categoryIcons[key].icon;
  return <Icon size={17} aria-hidden="true" />;
}
