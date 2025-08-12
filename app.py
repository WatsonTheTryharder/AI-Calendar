import streamlit as st
from streamlit.components.v1 import html
import datetime
import json
import os
import re

# Files for persistence
EVENTS_FILE = "events.json"
SETTINGS_FILE = "settings.json"

# Load events
if os.path.exists(EVENTS_FILE):
    with open(EVENTS_FILE, "r") as f:
        events = json.load(f)
else:
    events = {}

# Load settings
if os.path.exists(SETTINGS_FILE):
    with open(SETTINGS_FILE, "r") as f:
        settings = json.load(f)
else:
    settings = {"wake_time": "07:00", "sleep_time": "22:00"}

# Helper: parse HH:MM str to minutes since midnight
def time_to_minutes(t):
    h, m = map(int, t.split(":"))
    return h * 60 + m

# Helper: minutes to HH:MM str
def minutes_to_time(m):
    h = m // 60
    m = m % 60
    return f"{h:02d}:{m:02d}"

# AI Scheduler to rearrange flexible events within awake time
def schedule_flexible_events(date):
    day_events = events.get(date, [])
    if not day_events:
        return []

    wake_min = time_to_minutes(settings.get("wake_time", "07:00"))
    sleep_min = time_to_minutes(settings.get("sleep_time", "22:00"))
    total_awake = sleep_min - wake_min
    if total_awake <= 0:
        # Invalid wake/sleep times
        return day_events

    # Separate fixed and flexible events
    fixed_events = []
    flexible_events = []
    for ev in day_events:
        if "satisfaction" in ev:
            continue  # skip satisfaction entry
        if ev["mode"] == "Fixed":
            try:
                st_min = time_to_minutes(ev["start_time"])
                en_min = time_to_minutes(ev["end_time"])
                fixed_events.append((st_min, en_min, ev))
            except Exception:
                fixed_events.append((wake_min, wake_min + 60, ev))  # fallback 1 hr block
        else:
            flexible_events.append(ev)

    # Sort fixed events by start time
    fixed_events.sort(key=lambda x: x[0])

    # Build free time slots between fixed events inside wake/sleep
    free_slots = []
    current = wake_min
    for st_min, en_min, _ in fixed_events:
        if st_min > current:
            free_slots.append((current, st_min))
        current = max(current, en_min)
    if current < sleep_min:
        free_slots.append((current, sleep_min))

    free_time = sum(en - st for en, st in free_slots)

    # Sum durations of flexible events in minutes (read from event or default 1 hour)
    flex_durations = []
    for ev in flexible_events:
        dur_hours = ev.get("duration", 1)  # duration in hours, default 1 hour
        flex_durations.append(int(dur_hours * 60))
    total_flex_duration = sum(flex_durations)

    # Handle zero total flex duration to avoid division by zero
    if total_flex_duration == 0 and len(flexible_events) > 0:
        flex_durations = [60] * len(flexible_events)
        total_flex_duration = sum(flex_durations)

    if total_flex_duration > free_time and total_flex_duration > 0:
        ratio = free_time / total_flex_duration
        flex_durations = [int(d * ratio) for d in flex_durations]

    # Assign flexible events evenly into free slots
    new_flexible_schedules = []
    flex_index = 0
    for slot_start, slot_end in free_slots:
        slot_len = slot_end - slot_start
        while flex_index < len(flexible_events) and flex_durations[flex_index] <= slot_len:
            dur = flex_durations[flex_index]
            ev = flexible_events[flex_index]
            ev["start_time"] = minutes_to_time(slot_start)
            ev["end_time"] = minutes_to_time(slot_start + dur)
            slot_start += dur
            slot_len -= dur
            new_flexible_schedules.append(ev)
            flex_index += 1
        if flex_index >= len(flexible_events):
            break

    # Combine fixed and scheduled flexible events
    combined = []
    for _, _, ev in fixed_events:
        combined.append(ev)
    combined.extend(new_flexible_schedules)

    # Add satisfaction events if any
    for ev in day_events:
        if "satisfaction" in ev:
            combined.append(ev)

    return combined

# Main app
st.set_page_config(layout="wide")
st.title("AI Calendar with Scheduling")

tabs = st.tabs(["Add Event", "View Events", "Satisfaction", "Settings"])

# --- Tab 1: Add Event ---
with tabs[0]:
    st.header("Add Event")
    st.markdown("### Select multiple dates:")

    calendar_code = """
    <script>
    const selectedDates = new Set();
    function renderCalendar() {
        const container = document.getElementById("calendar-container");
        container.innerHTML = "";
        const today = new Date();
        const month = today.getMonth();
        const year = today.getFullYear();
        const firstDay = new Date(year, month, 1).getDay();
        const daysInMonth = new Date(year, month + 1, 0).getDate();

        const table = document.createElement("table");
        table.style.borderCollapse = "collapse";
        table.style.textAlign = "center";

        const headerRow = document.createElement("tr");
        ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].forEach(day => {
            const th = document.createElement("th");
            th.innerText = day;
            th.style.padding = "5px";
            headerRow.appendChild(th);
        });
        table.appendChild(headerRow);

        let date = 1;
        for (let i = 0; i < 6; i++) {
            const row = document.createElement("tr");
            for (let j = 0; j < 7; j++) {
                const cell = document.createElement("td");
                cell.style.padding = "10px";
                cell.style.border = "1px solid #ccc";
                if (i === 0 && j < firstDay) {
                    cell.innerHTML = "";
                } else if (date > daysInMonth) {
                    break;
                } else {
                    const fullDate = `${year}-${String(month + 1).padStart(2, "0")}-${String(date).padStart(2, "0")}`;
                    cell.innerText = date;
                    cell.onclick = () => {
                        if (selectedDates.has(fullDate)) {
                            selectedDates.delete(fullDate);
                            cell.style.backgroundColor = "";
                        } else {
                            selectedDates.add(fullDate);
                            cell.style.backgroundColor = "#90ee90";
                        }
                        document.getElementById("selected-dates").value = Array.from(selectedDates).join(",");
                    };
                    date++;
                }
                row.appendChild(cell);
            }
            table.appendChild(row);
        }
        container.appendChild(table);
    }
    window.addEventListener("DOMContentLoaded", renderCalendar);
    </script>
    <div id="calendar-container"></div>
    <br>
    <input type="text" id="selected-dates" placeholder="Selected dates will appear here" style="width:100%; padding:8px;">
    """
    html(calendar_code, height=400)

    raw_selected = st.text_input("Paste selected dates here (YYYY-MM-DD,...)", key="selected_dates_input")
    selected_dates = [d.strip() for d in raw_selected.split(",") if d.strip()]

    name = st.text_input("Event name")
    mode = st.radio("Event mode", ["Fixed", "Flexible"])
    if mode == "Fixed":
        start_time_str = st.text_input("Start time (HH:MM)", key="start_time_input")
        end_time_str = st.text_input("End time (HH:MM)", key="end_time_input")
        duration = None

        # Validate time format
        time_pattern = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
        if start_time_str and not time_pattern.match(start_time_str):
            st.error("Start time format invalid. Use HH:MM (24-hour).")
        if end_time_str and not time_pattern.match(end_time_str):
            st.error("End time format invalid. Use HH:MM (24-hour).")
    else:
        duration = st.slider("Estimated duration (hours)", 0.5, 6.0, 1.0, 0.5)
        start_time_str = None
        end_time_str = None

    if st.button("Add Event"):
        if not selected_dates or not name:
            st.warning("Please fill in all required fields.")
        else:
            for date in selected_dates:
                if date not in events:
                    events[date] = []
                events[date].append({
                    "name": name,
                    "mode": mode,
                    "start_time": start_time_str if start_time_str else None,
                    "end_time": end_time_str if end_time_str else None,
                    "duration": duration
                })
            with open(EVENTS_FILE, "w") as f:
                json.dump(events, f, indent=2)
            st.success(f"Event added to {len(selected_dates)} date(s).")

# --- Tab 2: View Events ---
with tabs[1]:
    st.header("View Events and AI-Optimized Schedule")
    view_date = st.date_input("Select a date", datetime.date.today())
    date_str = str(view_date)
    day_events = schedule_flexible_events(date_str)

    if day_events:
        st.subheader(f"Events on {date_str}")

        # We use a container to allow per-event widgets
        for i, ev in enumerate(day_events):
            if "satisfaction" in ev:
                st.markdown(f"**Satisfaction rating: {ev['satisfaction']}**")
                continue

            col1, col2 = st.columns([7, 1])
            with col1:
                st.markdown(f"**{ev['name']}** ({ev['mode']})")
                if ev["mode"] == "Fixed":
                    st.text(f"From {ev['start_time']} to {ev['end_time']}")
                else:
                    if ev.get("start_time") and ev.get("end_time"):
                        st.text(f"Scheduled: {ev['start_time']} - {ev['end_time']}")
                    else:
                        st.text("Flexible event (not scheduled)")

            with col2:
                if st.button("Delete", key=f"del-{date_str}-{i}"):
                    # Remove the event from events data
                    events[date_str] = [e for e in events.get(date_str, []) if e != ev]
                    with open(EVENTS_FILE, "w") as f:
                        json.dump(events, f, indent=2)
                    st.experimental_rerun()

    else:
        st.info("No events for this date.")

# --- Tab 3: Satisfaction ---
with tabs[2]:
    st.header("Daily Satisfaction")
    sat_date = st.date_input("Pick a date to rate", datetime.date.today())
    date_str = str(sat_date)
    satisfaction = st.slider("How satisfied were you today?", 0, 10, 5, key="satisfaction_slider")
    if st.button("Save Satisfaction"):
        if date_str not in events:
            events[date_str] = []
        # Remove previous satisfaction entries to avoid duplicates
        events[date_str] = [ev for ev in events[date_str] if "satisfaction" not in ev]
        events[date_str].append({"satisfaction": satisfaction})
        with open(EVENTS_FILE, "w") as f:
            json.dump(events, f, indent=2)
        st.success(f"Satisfaction saved for {date_str}.")

# --- Tab 4: Settings ---
with tabs[3]:
    st.header("Settings")
    wake_time = st.time_input("Wake-up time", datetime.time.fromisoformat(settings.get("wake_time", "07:00")))
    sleep_time = st.time_input("Sleep time", datetime.time.fromisoformat(settings.get("sleep_time", "22:00")))

    if st.button("Save Settings"):
        settings["wake_time"] = wake_time.strftime("%H:%M")
        settings["sleep_time"] = sleep_time.strftime("%H:%M")
        with open(SETTINGS_FILE, "w") as f:
            json.dump(settings, f, indent=2)
        st.success("Settings saved!")
