export type Diet = "veg" | "jain" | "eggetarian" | "nonveg";

export interface Profile {
  diet: string;
  diet_label?: string;
  allergens: string[];
  allergen_labels?: string[];
  city: string;
  budget: number | null;
  address: string | null;
  lat: number | null;
  lng: number | null;
  updated_at?: string | null;
  user_id?: string;
}

export interface PricingPolicy {
  currency: string;
  delivery_fee: number;
  tax_rate: number;
  high_value_threshold: number;
  confirmation_ttl_seconds: number;
  avg_speed_kmh: number;
  max_item_quantity: number;
  max_cart_lines: number;
}

export interface Meta {
  cities: string[];
  cuisines: string[];
  city_centers: Record<string, [number, number]>;
  diets: { value: string; label: string }[];
  allergens: { value: string; label: string }[];
  pricing: PricingPolicy;
  features: { ai_configured: boolean; ai_provider: string; ai_model: string | null };
}

export interface Dish {
  id: string;
  restaurant_id: string;
  name: string;
  price: number;
  veg_type: string;
  veg_label?: string;
  jain_friendly: boolean;
  allergens: string[];
  allergen_labels?: string[];
  spice_level: number;
  spice_label?: string;
  prep_minutes: number;
  rating: number;
  estimated_eta_minutes: number;
  distance_km?: number;
  compatible: boolean;
  incompatibility_reasons: string[];
}

export interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  description_flagged: boolean;
  rating: number;
  open_hours: string;
  is_open: boolean;
  orderable: boolean;
  price_band: number;
  price_level: string;
  lat: number;
  lng: number;
  distance_km: number;
  estimated_delivery_minutes: number | null;
  compatible_dish_count: number;
  total_dish_count: number;
  price_range: { min: number; max: number } | null;
  top_compatible_dishes: Dish[];
}

export interface BudgetInfo {
  profile_budget: number | null;
  max_total: number | null;
  effective_cap: number | null;
  remaining: number | null;
  within_budget: boolean | null;
  high_value_threshold: number;
  exceeds_high_value: boolean;
}

export interface CartRestaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  is_open: boolean;
  orderable: boolean;
  open_hours: string;
  description: string;
  description_flagged: boolean;
}

export interface CartItem {
  dish_id: string;
  restaurant_id: string;
  name: string;
  veg_type: string;
  veg_label?: string;
  jain_friendly: boolean;
  allergens: string[];
  spice_level: number;
  prep_minutes: number;
  rating: number;
  unit_price: number;
  quantity: number;
  line_total: number;
  compatible: boolean;
  incompatibility_reasons: string[];
}

export interface EtaBreakdown {
  prep_minutes: number;
  travel_minutes: number;
  pickup_buffer_minutes: number;
  distance_km: number;
  avg_speed_kmh: number;
  location_source: string;
}

export interface Cart {
  empty: boolean;
  cart_version: number;
  restaurant: CartRestaurant | null;
  items: CartItem[];
  line_count: number;
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  tax: number;
  total: number;
  eta_minutes: number | null;
  eta_breakdown: EtaBreakdown | null;
  budget: BudgetInfo;
  warnings: string[];
  updated_at: string | null;
}

export interface PreviewItem {
  dish_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
  prep_minutes: number;
}

export interface Preview {
  ok: true;
  confirmation_id: string;
  single_use: boolean;
  expires_at: string;
  expires_in_seconds: number;
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    rating: number;
    open_hours: string;
    description: string;
  };
  items: PreviewItem[];
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  tax: number;
  total: number;
  eta_minutes: number;
  eta_breakdown: EtaBreakdown | null;
  budget: BudgetInfo;
  requires_extra_confirmation: boolean;
  high_value_threshold: number;
  high_value_message: string | null;
  cart_hash: string;
  cart_version: number;
  summary_text: string;
  next_step: string;
}

export interface OrderStage {
  status: string;
  label: string;
  reached: boolean;
  current: boolean;
  at: string | null;
}

export interface OrderEvent {
  status: string;
  label: string;
  note: string;
  at: string | null;
}

export interface OrderItem {
  dish_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface Order {
  id: string;
  user_id: string;
  status: string;
  status_label: string;
  status_index: number;
  progress_percent: number;
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    rating: number;
    description: string;
    open_hours: string;
  } | null;
  items: OrderItem[];
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  tax: number;
  total: number;
  eta_minutes: number;
  remaining_minutes: number | null;
  placed_at: string | null;
  estimated_delivery_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  high_value: boolean;
  delivery_address: string;
  can_cancel: boolean;
  next_status: string | null;
  tracking: {
    stages: OrderStage[];
    events: OrderEvent[];
    progress_percent: number;
    remaining_minutes: number | null;
    note: string;
  };
}

export interface TraceStep {
  name: string;
  arguments: Record<string, unknown>;
  ok: boolean;
  summary: string;
  duration_ms: number;
}

export interface Card {
  type: string;
  // Card payloads come straight from tool results and differ per card type.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: any;
}

export interface ChatUsage {
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
  estimated_cost_usd?: number;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  trace: TraceStep[];
  cards: Card[];
  usage?: ChatUsage;
  created_at?: string | null;
  pending?: boolean;
  error?: boolean;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string | null;
  updated_at: string | null;
  last_message: string;
}

export interface AiStatus {
  configured: boolean;
  provider: string;
  model: string | null;
  base_url?: string | null;
  missing: string[];
  message: string;
  supported_providers?: string[];
}
