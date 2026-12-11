import { Link, NavLink } from "react-router";
import { QueryFeedback } from "@/shared/ui/Feedback";
import { formatLegalDate, type LegalSlug, useLegalDocument } from "./api";

const LEGAL_TABS: Array<{ slug: LegalSlug; to: string; label: string }> = [
  { slug: "datos-personales", to: "/datos-personales", label: "Tratamiento de datos" },
  { slug: "terminos", to: "/terminos", label: "Términos y condiciones" },
  { slug: "garantias", to: "/garantias", label: "Política de garantías" },
];

interface LegalDocumentPageProps {
  slug: LegalSlug;
  fallbackTitle: string;
  subtitle: string;
  showBackToRegister?: boolean;
}

export function LegalDocumentPage({
  slug,
  fallbackTitle,
  subtitle,
  showBackToRegister = false,
}: LegalDocumentPageProps) {
  const { data, isPending, error, refetch } = useLegalDocument(slug);
  const showPostSaleContact =
    (slug === "terminos" || slug === "garantias") && data?.post_sale_contact !== null;
  const contact = showPostSaleContact ? data?.post_sale_contact : null;
  const paragraphs = (data?.content ?? "")
    .split(/\n{2,}/)
    .map((paragraph) => paragraph.trim())
    .filter(Boolean);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <nav aria-label="Documentos legales" className="flex flex-wrap gap-2">
        {LEGAL_TABS.map((tab) => (
          <NavLink
            key={tab.slug}
            to={tab.to}
            className={({ isActive }) =>
              `inline-flex min-h-11 items-center rounded-[2px] border px-3.5 py-2 text-sm font-medium transition-colors ${
                isActive
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-background text-foreground hover:bg-surface-alt"
              }`
            }
          >
            {tab.label}
          </NavLink>
        ))}
      </nav>

      {isPending || error ? (
        <section className="rounded-[2px] border border-border bg-background p-5 sm:p-6 shadow-(--shadow-soft) space-y-4">
          <div>
            <h1 className="text-2xl font-bold text-foreground">{fallbackTitle}</h1>
            <p className="mt-1 text-sm text-muted">RM Shop · {subtitle}</p>
          </div>
          <QueryFeedback pending={isPending} error={error} retry={refetch} />
        </section>
      ) : (
        <article className="rounded-[2px] border border-border bg-background p-5 sm:p-6 shadow-(--shadow-soft) break-words">
          <header className="border-b border-border pb-4">
            <h1 className="text-2xl font-bold text-foreground">{data.title}</h1>
            <p className="mt-2 text-sm text-muted">
              RM Shop · {subtitle} · Última actualización: {formatLegalDate(data.updated_at)}
            </p>
          </header>

          <div className="mt-5 space-y-4 text-base leading-relaxed text-foreground">
            {paragraphs.map((paragraph, index) => (
              <p key={index} className="whitespace-pre-line">
                {paragraph}
              </p>
            ))}
          </div>

          {contact && (
            <section
              aria-labelledby="whatsapp-postventa"
              className="mt-8 space-y-3 rounded-[2px] border border-border-strong bg-surface-alt p-5"
            >
              <h2 id="whatsapp-postventa" className="text-lg font-bold text-foreground">
                Atención de postventa (cambios, garantías y devoluciones)
              </h2>
              <p className="text-base leading-relaxed text-foreground">
                Los cambios, garantías, devoluciones y reembolsos se gestionan directamente con la
                marca por WhatsApp, fuera del sitio web.
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <a
                  href={contact.whatsapp_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn-primary"
                >
                  Contactar por WhatsApp
                </a>
              </div>
              <p className="text-sm text-muted">
                ¿No tienes WhatsApp instalado? Contáctanos al número{" "}
                <a
                  href={`tel:+${contact.whatsapp_number}`}
                  className="font-semibold text-foreground underline underline-offset-4"
                >
                  {contact.display_number}
                </a>
                .
              </p>
            </section>
          )}

          <div className="mt-6 flex flex-wrap gap-3 border-t border-border pt-5">
            <Link to="/" className="btn-secondary">
              Volver al catálogo
            </Link>
            {showBackToRegister && (
              <Link to="/registro" className="btn-secondary">
                Ir al registro
              </Link>
            )}
          </div>
        </article>
      )}
    </div>
  );
}

export function TermsPage() {
  return (
    <LegalDocumentPage
      slug="terminos"
      fallbackTitle="Términos y Condiciones"
      subtitle="Condiciones de uso y compra en el Valle del Cauca"
    />
  );
}

export function WarrantyPage() {
  return (
    <LegalDocumentPage
      slug="garantias"
      fallbackTitle="Política de Garantías"
      subtitle="Condiciones de postventa, cambios y devoluciones"
    />
  );
}
