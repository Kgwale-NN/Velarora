import { Play, VolumeX } from "lucide-react";
import { useExamAlarms } from "./ExamAlarmsProvider";
import { text } from "../../lib/useResource";
import { computerLabel } from "../../lib/computerLabel";
import { examAlertActor, examAlertActivity } from "../../lib/examAlert";
import { Button } from "../Button/Button";
import { ResourceState } from "../ResourceState/ResourceState";
import styles from "./AlarmList.module.css";
export function AlarmList() {
  const alarms = useExamAlarms();
  return (
    <div className={styles.list}>
      <ResourceState
        variant="list"
        loading={alarms.loading}
        error={alarms.error}
        retry={alarms.reload}
      />
      {alarms.rows.map((alarm) => (
        <article key={Number(alarm.id)} className={styles.item}>
          <div className={styles.heading}>
            <strong>{examAlertActor(alarm)}{examAlertActivity(alarm)}</strong>
            <span>{alarm.pause_screen
              ? alarm.stopped_at ? "Resuming" : alarm.audio_active ? "Screen paused" : "Pause requested"
              : alarm.stopped_at ? "Stopping" : "Alarm active"}</span>
          </div>
          <small>{[alarm.student_name, alarm.student_number && computerLabel(alarm.computer_id, alarm.computer),
            alarm.classroom || "Your exam"].filter(Boolean).map(text).join(" · ")}</small>
          <Button
            variant="primary"
            disabled={!!alarm.stopped_at || alarms.busy !== null}
            busy={alarms.busy === Number(alarm.id)}
            onClick={() => void alarms.stop(Number(alarm.id))}
          >
            {alarm.pause_screen ? <Play size={15} /> : <VolumeX size={15} />}
            {alarm.pause_screen
              ? alarm.stopped_at ? "Resume requested" : "Resume screen"
              : alarm.stopped_at ? "Stop requested" : "Stop alarm"}
          </Button>
        </article>
      ))}
      {!alarms.loading && !alarms.error && !alarms.rows.length && (
        <p className={styles.empty}>No active exam alerts.</p>
      )}
    </div>
  );
}
