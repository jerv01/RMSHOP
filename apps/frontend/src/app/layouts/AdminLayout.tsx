import { useAuth, useUser } from "@clerk/react";
import { Link, NavLink, Outlet } from "react-router";
import { ProductSessionProvider } from "@/features/admin/products/ProductSession";
import { OrderSessionProvider } from "@/features/admin/orders/api";
import { SessionControls } from "@/features/auth/SessionControls";
import { BrandLogo } from "@/shared/ui/BrandLogo";

const links = [
  { to: "/admin/productos", label: "Productos" },
  { to: "/admin/inventario", label: "Inventario" },
  { to: "/admin/pedidos", label: "Pedidos" },
  { to: "/admin/administradores", label: "Administradores" },
  { to: "/admin/legal", label: "Legales" },
];

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `inline-flex min-h-11 items-center rounded-[2px] border px-3.5 py-2 text-sm font-semibold transition-colors ${
    isActive
      ? "border-primary bg-primary text-primary-foreground"
      : "border-transparent text-foreground hover:bg-surface-alt"
  }`;

export function AdminLayout() {
  const { userId, sessionId } = useAuth();
  const { user } = useUser();
  const isAdmin = user?.publicMetadata.role === "admin";

  return (
    <ProductSessionProvider key={userId ?? "anonymous"}>
      <div className="admin-shell flex min-h-screen flex-col overflow-x-hidden bg-background text-foreground">
        <a href="#contenido-admin" className="skip-link">
          Saltar al contenido
        </a>
        <div
          role="region"
          aria-label="Zona de administración"
          className="bg-primary px-4 py-2 text-center text-xs font-semibold uppercase tracking-wider text-primary-foreground"
        >
          Panel de administración · Solo personal autorizado
        </div>

        <header className="border-b border-border bg-background">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
            <div className="flex flex-wrap items-center gap-6">
              <Link
                to={isAdmin ? "/admin/productos" : "/admin/ingresar"}
                className="inline-flex min-h-11 items-center rounded-[2px]"
              >
                <BrandLogo subtitle="Panel de administración" />
              </Link>
              <nav aria-label="Navegación principal">
                <div className="flex flex-wrap items-center gap-2">
                  <NavLink to="/" end className={navLinkClass}>
                    Catálogo
                  </NavLink>
                  {isAdmin &&
                    links.map((link) => (
                      <NavLink key={link.to} to={link.to} className={navLinkClass}>
                        {link.label}
                      </NavLink>
                    ))}
                </div>
              </nav>
            </div>
            <div className="ml-auto flex flex-wrap items-center gap-2">
              {isAdmin && <SessionControls showOrders={false} />}
            </div>
          </div>
        </header>

        <main
          id="contenido-admin"
          tabIndex={-1}
          className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8"
        >
          <OrderSessionProvider>
            <Outlet key={`${userId}:${sessionId}:${isAdmin}`} />
          </OrderSessionProvider>
        </main>

        <footer className="border-t border-border bg-surface-alt">
          <div className="mx-auto max-w-6xl space-y-1 px-4 py-6 sm:px-6">
            <p className="text-xs font-semibold uppercase tracking-wider text-foreground">
              RM Shop · Valle del Cauca
            </p>
            <p className="text-xs text-muted">Panel de administración</p>
          </div>
        </footer>
      </div>
    </ProductSessionProvider>
  );
}
