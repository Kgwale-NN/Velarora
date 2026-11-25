import { PageSkeleton } from "../../components/PageSkeleton/PageSkeleton";
import { FormActions } from "../../components/FormActions/FormActions";
import { PageHeading } from "../../components/PageHeading/PageHeading";
import { useEffect, useState, type FormEvent } from "react";
import { api, json, errorText } from "../../lib/api";
import type { Notify } from "../../lib/types";
import { useResource } from "../../lib/useResource";
import { Select } from "../../components/Select/Select";
import { Button } from "../../components/Button/Button";
import { Panel } from "../../components/Panel/Panel";
import { ResourceState } from "../../components/ResourceState/ResourceState";
import styles from "./AppRules.module.css";
export function AppRules({ notify }: { notify: Notify }) {
  const r = useResource<{ mode: string; processes: string[] }>(
    "/teacher/policy",
  );
  const [mode, setMode] = useState("blocklist"),
    [processes, setProcesses] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (r.data) {
      setMode(r.data.mode);
      setProcesses(r.data.processes.join("\n"));
    }
  }, [r.data]);
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api(
        "/teacher/policy",
        json("PUT", {
          mode,
          processes: processes
            .split(/[\n,]+/)
            .map((s) => s.trim())
            .filter(Boolean),
        }),
      );
      notify("Application rules saved.");
    } catch (e) {
      notify(errorText(e), "error");
    } finally {
      setBusy(false);
    }
  }
  if (r.loading && !r.data) return <PageSkeleton />;
  return (
    <div className={styles.page}>
      <PageHeading
        title="Application rules"
        description="Choose which applications are allowed during your exams."
      />
      <ResourceState {...r} retry={r.reload} />
      {r.data && (
        <Panel title="Your exam policy">
          <form className={styles.form} onSubmit={save}>
            <Select
              label="Policy"
              value={mode}
              onChange={(value) => setMode(value)}
              options={[
                { value: "blocklist", label: "Block these apps" },
                { value: "allowlist", label: "Allow only these apps" },
              ]}
            />
            <label htmlFor="processes">Application file names</label>
            <textarea
              id="processes"
              className={styles.fieldarea}
              placeholder={"notepad.exe\nChatGPT.exe"}
              value={processes}
              onChange={(e) => setProcesses(e.target.value)}
            />
            <p className={styles.muted}>
              Write one executable name per line, such as notepad.exe. A
              forbidden app pauses that student’s screen or starts an alarm,
              depending on the workstation setup. Use the dashboard to resume
              the screen or stop the alarm.
            </p>
            <FormActions>
              <Button type="submit" busy={busy}>
                Save rules
              </Button>
            </FormActions>
          </form>
        </Panel>
      )}
    </div>
  );
}
