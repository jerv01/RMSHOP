import { useUser } from "@clerk/react";
import { Link, NavLink, Outlet } from "react-router";
import { SessionControls } from "@/features/auth/SessionControls";
import { CartCounter } from "@/features/cart/CartCounter";
import { ChatWidget } from "@/features/chatbot/ChatWidget";
import { env } from "@/shared/lib/env";
import { BrandLogo } from "@/shared/ui/BrandLogo";

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `inline-flex min-h-11 items-center rounded-[2px] border px-3.5 py-2 text-sm font-semibold transition-colors ${
    isActive
      ? "border-primary bg-primary text-primary-foreground"
      : "border-transparent text-foreground hover:bg-surface-alt"
  }`;

export function StoreLayout() {
  const { user } = useUser();
  const isAdmin = user?.publicMetadata.role === "admin";

  return (
    <div className="flex min-h-screen flex-col overflow-x-hidden bg-background text-foreground">
      <a href="#contenido" className="skip-link">
        Saltar al contenido
      </a>
      {/* Barra de anuncio superior monocromática */}
      <div
        role="region"
        aria-label="Anuncio de envíos"
        className="bg-primary px-4 py-2 text-center text-xs font-semibold uppercase tracking-wider text-primary-foreground"
      >
        Envíos en el Valle del Cauca: Cali $ 5.000 · Palmira, Jamundí y Yumbo $ 10.000
      </div>

      <header className="border-b border-border bg-background">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex flex-wrap items-center gap-6">
            <Link
              to="/"
              aria-label="RM Shop"
              className="inline-flex min-h-11 items-center rounded-[2px]"
            >
              <BrandLogo subtitle="Moda urbana · Valle del Cauca" />
            </Link>
            <nav aria-label="Navegación principal">
              <div className="flex flex-wrap items-center gap-2">
                <NavLink to="/" end className={navLinkClass}>
                  Catálogo
                </NavLink>
                {isAdmin && (
                  <NavLink to="/admin/productos" className={navLinkClass}>
                    Panel de administración
                  </NavLink>
                )}
              </div>
            </nav>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <CartCounter />
            <SessionControls />
          </div>
        </div>
      </header>

      <main
        id="contenido"
        tabIndex={-1}
        className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8"
      >
        <Outlet />
      </main>

      <footer className="border-t border-border bg-surface-alt">
        <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 py-6 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div className="space-y-1">
            <p className="text-xs font-semibold uppercase tracking-wider text-foreground">
              RM Shop · Valle del Cauca
            </p>
            <p className="text-xs text-muted">Moda urbana local · Cali, Palmira, Jamundí y Yumbo</p>
          </div>
          <nav
            aria-label="Información legal"
            className="flex flex-wrap items-center gap-x-5 gap-y-2"
          >
            <Link
              to="/datos-personales"
              className="inline-flex min-h-11 items-center text-xs font-medium text-foreground underline underline-offset-4 hover:text-muted"
            >
              Tratamiento de datos
            </Link>
            <Link
              to="/terminos"
              className="inline-flex min-h-11 items-center text-xs font-medium text-foreground underline underline-offset-4 hover:text-muted"
            >
              Términos y condiciones
            </Link>
            <Link
              to="/garantias"
              className="inline-flex min-h-11 items-center text-xs font-medium text-foreground underline underline-offset-4 hover:text-muted"
            >
              Política de garantías
            </Link>
            {env.instagramUrl && (
              <a
                href={env.instagramUrl}
                target="_blank"
                rel="noopener noreferrer"
                aria-label="Instagram de RM"
                className="inline-flex min-h-11 items-center gap-1.5 text-xs font-medium text-foreground underline underline-offset-4 hover:text-muted"
              >
                <svg
                  aria-hidden="true"
                  focusable="false"
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  className="shrink-0"
                >
                  <rect x="3" y="3" width="18" height="18" rx="5" />
                  <circle cx="12" cy="12" r="4" />
                  <circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none" />
                </svg>
                <span>Instagram</span>
              </a>
            )}
          </nav>
        </div>
      </footer>

      <ChatWidget />
    </div>
  );
}
