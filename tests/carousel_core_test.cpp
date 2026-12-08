// Host test for the cover carousel model in esphome/pw_carousel_core.h.
#include <cstdio>
#include <string>
#include "../esphome/pw_carousel_core.h"

int main() {
  int failures = 0;
  auto expect = [&](long got, long want, const char *what) {
    if (got != want) { std::printf("FAIL %s: %ld != %ld\n", what, got, want); failures++; }
  };
  using pw_carousel::Model;
  int start = 0, count = 0;

  // Music Assistant: opened before the queue is known.
  Model m;
  m.open(1, 1000);
  expect(m.is_open(), 1, "open");
  expect(m.target(), -1, "unknown target");
  expect(m.next_request(&start, &count, 1000), 1, "first request");
  expect(start, -1, "page around the playing track");
  expect(m.next_request(&start, &count, 1100), 0, "no duplicate request");
  m.set_queue(42, 100, pw_carousel::generation_of("queue-a"));
  m.answered(-1);
  expect(m.target(), 43, "offset kept after the queue arrives");
  expect(m.next_request(&start, &count, 1200), 1, "page of the target");
  expect(start, 40, "aligned page");
  expect(count, pw_carousel::PAGE, "page size");
  for (int i = 40; i < 50; i++) m.put(i, {"T" + std::to_string(i), "A", "", std::to_string(i)});
  m.answered(40);
  expect(m.next_request(&start, &count, 1300), 0, "neighbours loaded");

  // Multi swipe forward across a page boundary, clamped at the end.
  for (int i = 0; i < 6; i++) m.step(1, 2000 + i);
  expect(m.target(), 49, "six more steps");
  expect(m.next_request(&start, &count, 2100), 1, "next page for the neighbour");
  expect(start, 50, "neighbour page");
  expect(m.step(100, 2200), 1, "large step moves");
  expect(m.target(), 99, "clamped to the last track");
  expect(m.step(1, 2300), 0, "end of queue");
  expect(m.step(-200, 2400), 1, "back");
  expect(m.target(), 0, "clamped to the first track");
  expect(m.entry(45) != nullptr, 0, "far entries pruned");

  // Idle return and track change while browsing.
  expect(m.expired(2400 + pw_carousel::IDLE_MS - 1), 0, "not yet idle");
  expect(m.expired(2400 + pw_carousel::IDLE_MS), 1, "idle");
  m.close();
  m.open(-1, 9000);
  expect(m.target(), -1, "queue read again on open");
  m.set_queue(42, 100, pw_carousel::generation_of("queue-a"));
  expect(m.target(), 41, "previous track");
  m.set_queue(43, 100, pw_carousel::generation_of("queue-a"));
  expect(m.target(), 41, "browsed track kept when the queue advances");
  expect(m.offset(), -2, "offset follows");
  m.put(41, {"x", "", "", "41"});
  m.set_queue(0, 3, pw_carousel::generation_of("queue-b"));
  expect(m.entry(41) != nullptr, 0, "new queue drops entries");
  expect(m.target(), 0, "clamped into the new queue");

  // Retry an unanswered page after RETRY_MS.
  Model r;
  r.open(1, 0);
  r.set_queue(5, 50, 7);
  expect(r.next_request(&start, &count, 0), 1, "request");
  expect(r.next_request(&start, &count, pw_carousel::RETRY_MS - 1), 0, "waiting");
  expect(r.next_request(&start, &count, pw_carousel::RETRY_MS), 1, "retry");

  // An empty queue (nothing browsable) is known but has no target entries.
  Model e;
  e.open(1, 0);
  e.set_queue(-1, 0, 9);
  expect(e.known(), 0, "empty queue is not browsable");

  if (pw_carousel::caption(1) != "Nächster Titel" || pw_carousel::caption(-3) != "3 Titel zurück") {
    std::printf("FAIL caption\n");
    failures++;
  }
  if (pw_carousel::caption(1, true) != "Nächster Sender" || pw_carousel::caption(-1, true) != "Voriger Sender" ||
      pw_carousel::caption(2, true) != "2 Sender weiter" || pw_carousel::caption(0, true) != "Läuft gerade") {
    std::printf("FAIL station caption\n");
    failures++;
  }
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
