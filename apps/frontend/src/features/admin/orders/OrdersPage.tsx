import { Link, useSearchParams } from "react-router";
import type { OrderStatusCode } from "@/features/orders/types";
import { ApiError } from "@/shared/api/client";
import { formatCOP } from "@/shared/lib/formatCOP";
import { ORDERS_PAGE_SIZE, useAdminOrders } from "./api";
import { OrderDate, OrderQueryFeedback, orderStatusLabels } from "./presentation";

export function OrdersPage() {
  const [search, setSearch] = useSearchParams();
  const rawStatus = search.get("status") ?? "";
  const status = Object.hasOwn(orderStatusLabels, rawStatus) ? (rawStatus as OrderStatusCode) : "";
  const rawPage = search.get("page") ?? "1";
  const page =
    /^[1-9]\d*$/.test(rawPage) && Number.isSafeInteger(Number(rawPage)) ? Number(rawPage) : 1;
  const orders = useAdminOrders(page, status);
  const data = orders.allowed && !orders.error ? orders.data : undefined;
  const missingPage = orders.error instanceof ApiError && orders.error.status === 404;
  function navigate(nextPage: number, nextStatus = status) {
    const params = new URLSearchParams();
    if (nextStatus) params.set("status", nextStatus);
    if (nextPage > 1) params.set("page", String(nextPage));
    setSearch(params);
  }
  if (!orders.allowed) return <p role="alert">No tienes permisos para administrar pedidos.</p>;
  return (
    <div className="space-y-6">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Ventas · Administración</p>
          <h1>Pedidos</h1>
          <p className="muted">Consulta los pedidos de todos los clientes y su estado actual.</p>
        </div>
        <button
          className="btn-secondary"
          disabled={orders.isFetching}
          onClick={() => void orders.refetch()}
        >
          Actualizar pedidos
        </button>
      </header>
      <label className="field max-w-sm">
        Filtrar por estado
        <select
          value={status}
          onChange={(event) => navigate(1, event.target.value as OrderStatusCode | "")}
        >
          <option value="">Todos los estados</option>
          {Object.entries(orderStatusLabels).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <p className="muted text-sm">
        Actualización automática cada 10 segundos mientras esta pestaña está activa. Horas de
        Colombia.
      </p>
      {missingPage ? (
        <div className="panel space-y-3">
          <p role="alert">Esta página de pedidos ya no está disponible.</p>
          <button className="btn-secondary" onClick={() => navigate(1)}>
            Volver a la primera página
          </button>
        </div>
      ) : (
        <OrderQueryFeedback
          pending={orders.isPending}
          error={orders.error}
          retry={orders.refetch}
        />
      )}
      {data && (
        <>
          <p role="status">
            {data.count} pedidos en total{status ? " con este estado" : ""}.
          </p>
          {data.results.length === 0 ? (
            <div className="panel space-y-3">
              <p>{status ? "No hay pedidos con este estado." : "No hay pedidos"}</p>
              {status && (
                <button className="btn-secondary" onClick={() => navigate(1, "")}>
                  Quitar filtro
                </button>
              )}
            </div>
          ) : (
            <ul aria-label="Pedidos de todos los clientes" className="space-y-3">
              {data.results.map((order) => (
                <li
                  key={order.order_number}
                  className="panel grid gap-4 sm:grid-cols-2 lg:grid-cols-[1fr_1.5fr_1.5fr_1fr_auto] lg:items-center"
                >
                  <div>
                    <h2 className="text-base">{order.order_number}</h2>
                    <span className="badge">{order.status_label}</span>
                  </div>
                  <div className="min-w-0">
                    <p>{order.customer.full_name || order.customer.email}</p>
                    <p className="muted break-words text-sm">{order.customer.email}</p>
                  </div>
                  <p className="muted text-sm">
                    <OrderDate value={order.created_at} />
                  </p>
                  <p className="font-semibold">{formatCOP(Number(order.total))}</p>
                  <Link
                    className="btn-secondary"
                    aria-label={`Ver detalle de ${order.order_number}`}
                    to={`/admin/pedidos/${encodeURIComponent(order.order_number)}`}
                  >
                    Ver detalle
                  </Link>
                </li>
              ))}
            </ul>
          )}
          {data.count > 0 && (
            <nav
              aria-label="Paginación de pedidos"
              className="flex flex-wrap items-center justify-between gap-3"
            >
              <button
                className="btn-secondary"
                disabled={!data.previous || page <= 1 || orders.isFetching}
                onClick={() => navigate(page - 1)}
              >
                Anterior
              </button>
              <p>
                Página {page} de {Math.max(1, Math.ceil(data.count / ORDERS_PAGE_SIZE))}
              </p>
              <button
                className="btn-secondary"
                disabled={!data.next || orders.isFetching}
                onClick={() => navigate(page + 1)}
              >
                Siguiente
              </button>
            </nav>
          )}
        </>
      )}
    </div>
  );
}
