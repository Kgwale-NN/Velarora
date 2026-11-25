import { useState, type FormEvent } from "react";
import { Button } from "../../components/Button/Button";
import { FormActions } from "../../components/FormActions/FormActions";
import { Input } from "../../components/Input/Input";
import { Modal } from "../../components/Modal/Modal";
import { PageHeading } from "../../components/PageHeading/PageHeading";
import { Panel } from "../../components/Panel/Panel";
import { PasswordField } from "../../components/PasswordField/PasswordField";
import { RecordTable } from "../../components/RecordTable/RecordTable";
import { ResourceState } from "../../components/ResourceState/ResourceState";
import { api, errorText, json } from "../../lib/api";
import type { Notify } from "../../lib/types";
import { text, useResource, type Row } from "../../lib/useResource";
import styles from "./Students.module.css";

export function Students({ notify }: { notify: Notify }) {
  const roster = useResource<Row[]>("/teacher/students");
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<{ mode: "edit" | "delete"; student: Row } | null>(null);
  const [error, setError] = useState("");

  async function addStudent(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = Object.fromEntries(new FormData(form));
    setBusy(true);
    try {
      await api("/teacher/students", json("POST", fields));
      form.reset();
      roster.reload();
      notify("Student added.");
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setBusy(false);
    }
  }

  function choose(mode: "edit" | "delete", student: Row) {
    setError("");
    setAction({ mode, student });
  }

  async function changeStudent(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    if (!action || busy) return;
    const fields = event ? Object.fromEntries(new FormData(event.currentTarget)) : null;
    setBusy(true);
    setError("");
    try {
      await api(`/teacher/students/${Number(action.student.id)}`,
        fields ? json("PUT", fields) : { method: "DELETE" });
      setAction(null);
      roster.reload();
      notify(fields ? "Student updated." : "Student deleted.");
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.page}>
      <PageHeading title="Students" description="Set up student accounts for your exams." />
      <Panel title="Add student">
        <form className={styles.form} onSubmit={addStudent}>
          <Input label="Student name" name="display_name" required maxLength={100} />
          <Input label="Student number" name="student_number" required inputMode="numeric"
            pattern="[0-9]{9}" hint="Enter exactly 9 digits." />
          <PasswordField label="Password" name="password" autoComplete="new-password" required />
          <FormActions>
            <Button type="submit" busy={busy}>Add student</Button>
          </FormActions>
        </form>
      </Panel>
      <Panel title="Student roster">
        <ResourceState {...roster} retry={roster.reload} />
        {roster.data && (
          <RecordTable label="Student roster" rows={roster.data} columns={[
            { key: "display_name", label: "Student name" },
            { key: "student_number", label: "Student number" },
            { key: "actions", label: "Actions", render: (student) => (
              <div className={styles.actions}>
                <Button disabled={busy} aria-label={`Edit ${text(student.display_name)}`}
                  onClick={() => choose("edit", student)}>Edit</Button>
                <Button disabled={busy} variant="danger" aria-label={`Delete ${text(student.display_name)}`}
                  onClick={() => choose("delete", student)}>Delete</Button>
              </div>
            ) },
          ]} />
        )}
      </Panel>
      {action?.mode === "edit" && (
        <Modal title="Edit student" onClose={() => setAction(null)} busy={busy}>
          <form className={styles.form} onSubmit={changeStudent}>
            <Input label="Student name" name="display_name" required maxLength={100}
              defaultValue={text(action.student.display_name)} />
            <Input label="Student number" name="student_number" required inputMode="numeric"
              pattern="[0-9]{9}" hint="Enter exactly 9 digits."
              defaultValue={text(action.student.student_number)} />
            <PasswordField label="New password" name="password" autoComplete="new-password"
              aria-describedby="student-password-help" />
            <small id="student-password-help">Leave this blank to keep the current password.</small>
            {error && <p role="alert">{error}</p>}
            <FormActions>
              <Button disabled={busy} onClick={() => setAction(null)}>Cancel</Button>
              <Button type="submit" busy={busy}>Save changes</Button>
            </FormActions>
          </form>
        </Modal>
      )}
      {action?.mode === "delete" && (
        <Modal title="Delete student?" onClose={() => setAction(null)} busy={busy}>
          <p>Remove <strong>{text(action.student.display_name)}</strong> ({text(action.student.student_number)})
            from your roster? Their past exam reports stay available.</p>
          {error && <p role="alert">{error}</p>}
          <footer>
            <Button disabled={busy} onClick={() => setAction(null)}>Cancel</Button>
            <Button variant="danger" busy={busy} onClick={() => void changeStudent()}>Delete student</Button>
          </footer>
        </Modal>
      )}
    </div>
  );
}
