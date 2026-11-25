import { computerLabel } from "./computerLabel";
import { type Row, text } from "./useResource";

export function examAlertActor(row: Row): string {
  return row.student_number
    ? `Student ${text(row.student_number)}`
    : computerLabel(row.computer_id, row.computer || row.computer_name);
}

export function examAlertActivity(row: Row): string {
  const app = text(row.class_name || row.app_name || row.process_name || row.app);
  if (row.source === "usb" || app === "USB storage inserted") {
    return "’s workstation detected a USB storage device.";
  }
  const name = app.toLowerCase() === "notepad.exe" ? "Notepad" : app;
  return row.source === "vision" || name === "ChatGPT" || name === "Claude"
    ? ` had ${name} on screen.`
    : ` opened ${name}.`;
}
