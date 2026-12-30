// Each call appends one digit to a trace. The two stopping paths need a
// separate process; only the returning controls are random round trips.
#include <stdint.h>
#include <stdlib.h>

#define KEEP __attribute__((noinline))
typedef volatile uint32_t trace;

KEEP trace *try_buffer(trace *events, int ok) {
    *events = *events * 10 + 1;
    return ok ? events : NULL;
}

KEEP void allocation_failed(trace *events) {
    *events = *events * 10 + 2;
    _Exit(21);
}

KEEP void format_buffer(trace *events) {
    *events = *events * 10 + 3;
}

KEEP void report_failure(trace *events) {
    *events = *events * 10 + 4;
    _Exit(42);
}

KEEP void terminal_paths(trace *events, int ok) {
    trace *p = try_buffer(events, ok);
    if (!p) allocation_failed(events);
    format_buffer(p);
    report_failure(p);
}

KEEP trace *mixed_paths(trace *events, int ok) {
    if (ok < 0) report_failure(events);
    trace *p = try_buffer(events, ok);
    if (!p) allocation_failed(events);
    format_buffer(p);
    return p;
}

KEEP void returning_log(trace *events) {
    *events = *events * 10 + 5;
}

//@ u32 after_log u32*
KEEP uint32_t after_log(trace *events) {
    returning_log(events);
    format_buffer(events);
    return *events;
}

KEEP void conditional_stop(trace *events, int stop) {
    if (stop) allocation_failed(events);
    *events = *events * 10 + 6;
}

KEEP uint32_t after_conditional(trace *events, int stop) {
    conditional_stop(events, stop);
    format_buffer(events);
    return *events;
}

KEEP uint32_t after_callback(trace *events, void (*notify)(trace *)) {
    notify(events);
    format_buffer(events);
    return *events;
}

//@ u32 normal_paths u32*
KEEP uint32_t normal_paths(trace *events) {
    after_conditional(events, 0);
    return after_callback(events, returning_log);
}
