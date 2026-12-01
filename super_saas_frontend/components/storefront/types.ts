export interface ModifierOptionResponse {
  id: number;
  name: string;
  description?: string | null;
  price_delta: string | number;
  is_default: boolean;
  is_active: boolean;
  order_index: number;
}

export interface ModifierGroupResponse {
  id: number;
  name: string;
  description?: string | null;
  required: boolean;
  min_required?: number;
  min_selection: number;
  max_selection: number;
  options: ModifierOptionResponse[];
}

export interface PublicMenuItem {
  id: number;
  category_id: number | null;
  name: string;
  description?: string | null;
  price_cents: number;
  image_url?: string | null;
  is_active?: boolean;
  is_popular?: boolean;
  featured?: boolean;
  orderCount?: number;
  isAvailable?: boolean;
  tags?: string[];
  modifier_groups?: ModifierGroupResponse[];
}

export interface PublicMenuCategory {
  id: number;
  name: string;
  emoji?: string;
  sort_order: number;
  items: PublicMenuItem[];
}

export type CategoryIconKey = "burger" | "meal" | "drink" | "pizza" | "dessert" | "generic";

export interface StorefrontBanner {
  name: string;
  image_url: string;
  desktop_image_url?: string | null;
  image_only: boolean;
  title: string;
  subtitle: string;
  button_label: string;
  text_color: string;
  button_color: string;
  position: "left" | "center" | "right";
  overlay: number;
  active: boolean;
  starts_on?: string | null;
  ends_on?: string | null;
  action: "none" | "product" | "category" | "coupon" | "menu" | "external";
  target_id?: number | null;
  external_url?: string | null;
}

export interface StorefrontDesign {
  action_icon_tone?: "auto" | "dark" | "light";
  banners: StorefrontBanner[];
  category_icons: Record<number, CategoryIconKey>;
}

export interface PublicSettings {
  storefront_design?: StorefrontDesign | null;
  banner_coupon_codes?: Record<number, string>;
  cover_image_url?: string | null;
  cover_video_url?: string | null;
  logo_url?: string | null;
  theme?: string | null;
  primary_color?: string | null;
  secondary_color?: string | null;
  button_radius?: number | null;
  font_family?: string | null;
  layout_variant?: "clean" | "modern" | "commercial" | null;
  button_color?: string | null;
  hero_overlay_opacity?: number | null;
}

export interface PublicMenuResponse {
  tenant_id: number;
  slug: string;
  tenant: {
    id: number;
    slug: string;
    name: string;
    custom_domain?: string | null;
    is_open?: boolean | null;
    manual_open_status?: boolean | null;
    estimated_prep_time?: string | null;
    delivery_fee?: number | null;
  };
  public_settings?: PublicSettings | null;
  categories: PublicMenuCategory[];
  items_without_category: PublicMenuItem[];
  promo_code?: string | null;
  promo_description?: string | null;
}

export interface CartItem {
  item: PublicMenuItem;
  quantity: number;
  selected_modifiers?: Array<{
    group_id: number;
    option_id: number;
    name: string;
    price_cents: number;
  }>;
}

export interface SelectedModifier {
  groupId: number;
  groupName: string;
  optionId: number;
  optionName: string;
  price: number;
  quantity: number;
}

export interface CartItemWithModifiers {
  id: string;
  menuItemId: number;
  name: string;
  price: number;
  quantity: number;
  modifiers: SelectedModifier[];
  note: string;
  totalPrice: number;
}
