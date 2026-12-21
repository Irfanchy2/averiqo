import { NotIntegrated, PageBody, PageHeader } from "@/components/shell/page";
import { Panel, PanelBody, PanelHeader } from "@/components/ui/card";

export interface PlannedPageProps {
  title: string;
  phase: number;
  summary: string;
  scope: string[];
  dependsOn?: string[];
  blockers?: string[];
}

/** Honest placeholder for modules on the roadmap: what will be here, what it depends on and what
 * blocks it. Never shows sample or simulated numbers. */
export function PlannedPage({ title, phase, summary, scope, dependsOn, blockers }: PlannedPageProps) {
  return (
    <>
      <PageHeader title={title} description={summary} />
      <PageBody>
        <NotIntegrated phase={phase} what={`${title} is scheduled for roadmap phase ${phase}.`}>
          This page intentionally shows no data until the module exists. Nothing here is mocked or simulated.
        </NotIntegrated>
        <div className="grid gap-3 lg:grid-cols-3">
          <Panel className="lg:col-span-2">
            <PanelHeader title="Planned scope" />
            <PanelBody>
              <ul className="space-y-1.5 text-[12.5px] text-muted">
                {scope.map((s) => (
                  <li key={s} className="flex gap-2">
                    <span className="mt-[7px] inline-block size-1 shrink-0 rounded-full bg-dim" />
                    <span>{s}</span>
                  </li>
                ))}
              </ul>
            </PanelBody>
          </Panel>
          <div className="space-y-3">
            {dependsOn?.length ? (
              <Panel>
                <PanelHeader title="Depends on" />
                <PanelBody>
                  <ul className="space-y-1 text-[12px] text-muted">
                    {dependsOn.map((d) => (
                      <li key={d}>{d}</li>
                    ))}
                  </ul>
                </PanelBody>
              </Panel>
            ) : null}
            {blockers?.length ? (
              <Panel>
                <PanelHeader title="External blockers" />
                <PanelBody>
                  <ul className="space-y-1 text-[12px] text-warn">
                    {blockers.map((b) => (
                      <li key={b}>{b}</li>
                    ))}
                  </ul>
                </PanelBody>
              </Panel>
            ) : null}
          </div>
        </div>
      </PageBody>
    </>
  );
}
