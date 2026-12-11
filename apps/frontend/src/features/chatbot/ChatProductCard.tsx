import { useState } from "react";
import { Link } from "react-router";
import { useAddCartItem } from "@/features/cart/api";
import { formatCOP } from "@/shared/lib/formatCOP";
import type { ChatProduct } from "./types";

const MAX_VARIANTS = 4;

/** Tarjeta con datos reales del catálogo que devolvió el asistente (HU-52). */
export function ChatProductCard({ product }: { product: ChatProduct }) {
  const addCartItem = useAddCartItem();
  const [addedVariantId, setAddedVariantId] = useState<number | null>(null);
  const variants = product.variants.slice(0, MAX_VARIANTS);

  function handleAdd(variantId: number) {
    if (addCartItem.isPending) return;
    setAddedVariantId(null);
    addCartItem.mutate(
      { variant_id: variantId, quantity: 1 },
      { onSuccess: () => setAddedVariantId(variantId) },
    );
  }

  return (
    <article
      aria-label={product.name}
      className="mt-2 space-y-2 rounded-[2px] border border-border bg-background p-3 text-base"
    >
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="font-semibold">{product.name}</h4>
        <span className="shrink-0 font-medium">{formatCOP(Number(product.price))}</span>
      </div>
      <ul className="space-y-1.5">
        {variants.map((variant) => {
          const inStock = variant.available_stock > 0;
          const label = `${variant.color} · ${variant.size}`;
          return (
            <li key={variant.id} className="flex items-center justify-between gap-2">
              <span>
                {label}{" "}
                <span className={inStock ? "text-success" : "text-error-text"}>
                  {inStock ? `Disponible (${variant.available_stock})` : "Agotada"}
                </span>
              </span>
              {inStock && (
                <button
                  type="button"
                  className="btn-secondary min-h-9 px-3 py-1 text-xs"
                  disabled={addCartItem.isPending}
                  aria-label={`Agregar ${product.name} ${label} al carrito`}
                  onClick={() => handleAdd(variant.id)}
                >
                  {addedVariantId === variant.id ? "Agregado" : "Agregar"}
                </button>
              )}
            </li>
          );
        })}
      </ul>
      {addCartItem.isError && (
        <p role="alert" className="text-error-text">
          {addCartItem.error.message}
        </p>
      )}
      <Link to={`/producto/${product.slug}`} className="inline-block font-medium underline">
        Ver producto
      </Link>
    </article>
  );
}
