import { LegalDocumentPage } from "./LegalDocumentPage";

export function DataPolicyPage() {
  return (
    <LegalDocumentPage
      slug="datos-personales"
      fallbackTitle="Política de Tratamiento de Datos Personales"
      subtitle="Cumplimiento de la Ley 1581 de 2012 (Colombia)"
      showBackToRegister
    />
  );
}
