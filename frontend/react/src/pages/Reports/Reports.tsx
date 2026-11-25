import { PageSkeleton } from "../../components/PageSkeleton/PageSkeleton";
import { PageHeading } from "../../components/PageHeading/PageHeading";
import { useState } from "react";
import { FileDown, Eye, ArrowLeft } from "lucide-react";
import { useResource, text, type Row } from "../../lib/useResource";
import { download, errorText } from "../../lib/api";
import type { Notify } from "../../lib/types";
import { Button } from "../../components/Button/Button";
import { Panel } from "../../components/Panel/Panel";
import { RecordTable } from "../../components/RecordTable/RecordTable";
import { ResourceState } from "../../components/ResourceState/ResourceState";
import { Snapshot } from "../../components/Snapshot/Snapshot";
import { Input } from "../../components/Input/Input";
import styles from "./Reports.module.css";
export function Reports({ notify }: { notify: Notify }) {
  const [number, setNumber] = useState("");
  const [filter, setFilter] = useState("");
  const query = filter ? `?${new URLSearchParams({ student_number: filter })}` : "";
  const r = useResource<Row[]>(`/teacher/reports${query}`);
  const [selected, setSelected] = useState<number | null>(null),
    [shot, setShot] = useState<number | null>(null);
  return (
    <div className={styles.page}>
      <PageHeading
        title="Exam reports"
        description="Review completed exams and download their reports."
      />
      {selected !== null ? (
        <Details
          id={selected}
          studentNumber={filter}
          query={query}
          back={() => setSelected(null)}
          notify={notify}
          showShot={setShot}
        />
      ) : (
        <>
          <Panel>
            <form className={styles.actions} onSubmit={(event) => {
              event.preventDefault();
              setFilter(number.trim());
            }}>
              <Input label="Student number" value={number} maxLength={64}
                onChange={(event) => setNumber(event.target.value)} />
              <Button type="submit">Search reports</Button>
              {filter && <Button onClick={() => { setNumber(""); setFilter(""); }}>Clear filter</Button>}
            </form>
            {filter && <p>Showing reports for student {filter}</p>}
          </Panel>
          {r.loading && !r.data && <PageSkeleton />}
          <ResourceState {...r} retry={r.reload} />
          {r.data?.length === 0 && <Panel><p>{filter ? "No exam reports found for this student number." : "No exam reports yet."}</p></Panel>}
          {!!r.data?.length && (
            <RecordTable
              rows={r.data}
              columns={[
                { key: "id", label: "Exam" },
                { key: "group_name", label: "Classroom" },
                { key: "started_at", label: "Started" },
                { key: "ended_at", label: "Ended" },
                ...(!filter ? [{ key: "total_events", label: "Captures" }, { key: "alert_count", label: "Alerts" }] : []),
                {
                  key: "view",
                  label: "Report",
                  render: (row) => (
                    <Button onClick={() => setSelected(Number(row.id))}>
                      <Eye size={17} />
                      View
                    </Button>
                  ),
                },
              ]}
            />
          )}
        </>
      )}
      {shot !== null && <Snapshot id={shot} onClose={() => setShot(null)} />}
    </div>
  );
}
function Details({
  id,
  studentNumber,
  query,
  back,
  notify,
  showShot,
}: {
  id: number;
  studentNumber: string;
  query: string;
  back: () => void;
  notify: Notify;
  showShot: (id: number) => void;
}) {
  const r = useResource<{
    run: Row;
    alerts: Row[];
    classes: Row[];
    students: Row[];
    computers: Row[];
    applications: Row[];
  }>(`/teacher/reports/${id}${query}`);
  async function save(kind: string) {
    try {
      const suffix = studentNumber ? `-student-${studentNumber.replace(/[^\w-]/g, "_")}` : "";
      await download(`/teacher/reports/${id}/${kind}${query}`, `exam-${id}${suffix}.${kind}`);
    } catch (e) {
      notify(errorText(e), "error");
    }
  }
  return (
    <>
      <div className={styles.actions}>
        <Button onClick={back}>
          <ArrowLeft size={17} />
          All reports
        </Button>
        <Button onClick={() => save("pdf")}>
          <FileDown size={17} />
          Download PDF
        </Button>
        <Button onClick={() => save("csv")}>Download CSV</Button>
      </div>
      <ResourceState {...r} retry={r.reload} />
      {r.data && (
        <>
          <Panel title={"Exam " + id}>
            {studentNumber && <p>Student {text(r.data.run.student_number)}{r.data.run.student_name ? ` · ${text(r.data.run.student_name)}` : ""}</p>}
            <p>
              {text(r.data.run.started_at)} — {text(r.data.run.ended_at)}
            </p>
            <p>
              {text(r.data.run.model_name)} · {text(r.data.run.status)}
            </p>
          </Panel>
          {(["applications", "classes", "students", "computers"] as const).map(
            (key) => (
              <Panel
                key={key}
                title={key.charAt(0).toUpperCase() + key.slice(1)}
              >
                <RecordTable
                  rows={r.data![key]}
                  columns={Object.keys(r.data![key][0] || {})
                    .slice(0, 6)
                    .map((k) => ({ key: k, label: k.replaceAll("_", " ") }))}
                />
              </Panel>
            ),
          )}
          <Panel title="Alerts">
            <RecordTable
              rows={r.data.alerts}
              columns={[
                { key: "created_at", label: "Time" },
                { key: "student_number", label: "Student number" },
                { key: "computer", label: "Computer" },
                { key: "class_name", label: "Detection" },
                {
                  key: "event_id",
                  label: "Screenshot",
                  render: (a) => a.has_frame ? (
                    <Button onClick={() => showShot(Number(a.event_id))}>
                      View screen
                    </Button>
                  ) : "—",
                },
              ]}
            />
          </Panel>
        </>
      )}
    </>
  );
}
