//! Planned events to Linux input operations, and the background-mode rule.
//!
//! Background mode never touches the pointer or the keyboard: on Linux it
//! acts only through AT-SPI on the bound target's elements (`press #N`,
//! `type #N`, `focus #N`), so coordinate input is refused there. Drive mode
//! posts system input through XTest (X11) or the RemoteDesktop portal
//! (Wayland); both use the operations below.

use freefall_client_core::backend::Input;
use freefall_client_core::lines::Button;
use freefall_client_core::plan::{Held, PlannedEvent};
use freefall_client_core::privacy::TargetBinding;
use freefall_client_core::protocol::Mode;

use crate::keysyms;

#[derive(Debug, Clone, PartialEq)]
pub enum Op {
    /// Absolute pointer position in global points (X11 root pixels).
    Motion {
        x: f64,
        y: f64,
    },
    Button {
        button: Button,
        press: bool,
    },
    /// X button 4 to 7, `count` clicks.
    Scroll {
        x_button: u8,
        count: u32,
    },
    Key {
        keysym: u32,
        press: bool,
    },
    Sleep {
        ms: u64,
    },
}

pub fn ops(events: &[PlannedEvent]) -> Result<Vec<Op>, String> {
    let mut out = Vec::new();
    for e in events {
        match e {
            PlannedEvent::MouseMove { x, y } => out.push(Op::Motion { x: *x, y: *y }),
            PlannedEvent::MouseDown { button } => out.push(Op::Button {
                button: *button,
                press: true,
            }),
            PlannedEvent::MouseUp { button } => out.push(Op::Button {
                button: *button,
                press: false,
            }),
            PlannedEvent::Scroll { dx, dy } => {
                for (b, n) in keysyms::scroll_buttons(*dx, *dy) {
                    out.push(Op::Scroll { x_button: b, count: n });
                }
            }
            PlannedEvent::KeyDown { key } => out.push(Op::Key {
                keysym: keysyms::keysym(key)?,
                press: true,
            }),
            PlannedEvent::KeyUp { key } => out.push(Op::Key {
                keysym: keysyms::keysym(key)?,
                press: false,
            }),
            PlannedEvent::Unicode { text } => {
                for c in text.chars() {
                    let keysym = keysyms::char_keysym(c).ok_or("bad_command: control character in text")?;
                    out.push(Op::Key { keysym, press: true });
                    out.push(Op::Key { keysym, press: false });
                }
            }
            PlannedEvent::Sleep { ms } => out.push(Op::Sleep { ms: *ms }),
        }
    }
    Ok(out)
}

pub const OFF_TARGET: &str = "off_target_window";
pub const NOT_IN_FRONT: &str = "off_target_window: the target app is not in front";

/// Drive mode: may `op` go out now? Pointer moves must end on the target's
/// window, and presses and scrolls happen where the pointer is (`cursor`),
/// so that point must be the target's too. Key presses need the target to
/// have the keyboard focus. Releases and pauses always go out, so nothing is
/// ever left held.
pub fn allowed(
    op: &Op,
    cursor: (f64, f64),
    on_target: &dyn Fn(f64, f64) -> bool,
    focused: &dyn Fn() -> bool,
) -> Result<(), String> {
    let ok = match op {
        Op::Motion { x, y } => on_target(*x, *y),
        Op::Button { press: true, .. } | Op::Scroll { .. } => on_target(cursor.0, cursor.1),
        Op::Key { press: true, .. } => {
            return if focused() { Ok(()) } else { Err(NOT_IN_FRONT.into()) };
        }
        Op::Button { press: false, .. } | Op::Key { press: false, .. } | Op::Sleep { .. } => true,
    };
    if ok { Ok(()) } else { Err(OFF_TARGET.into()) }
}

/// What [`drive`] needs from the X server.
pub trait Sink {
    fn send(&mut self, op: &Op) -> Result<(), String>;
    /// Where the pointer is now (root pixels).
    fn cursor(&self) -> Result<(f64, f64), String>;
    /// Is this point on a window of the target app, with nothing over it?
    fn on_target(&self, x: f64, y: f64) -> bool;
    /// Does the target app have the keyboard focus?
    fn focused(&self) -> bool;
}

/// Post `events`, checking each operation with [`allowed`] right before it
/// goes out (a typed character at a time). `held` follows every event that
/// went out whole. On a refusal or a failed send, everything held is let go
/// (`Held::let_go_events`, unchecked) before the error is returned.
pub fn drive(events: &[PlannedEvent], held: &mut Held, sink: &mut dyn Sink) -> Result<(), String> {
    for e in events {
        let result = ops(std::slice::from_ref(e)).and_then(|ops| {
            for op in &ops {
                let cursor = sink.cursor()?;
                allowed(op, cursor, &|x, y| sink.on_target(x, y), &|| sink.focused())?;
                sink.send(op)?;
            }
            Ok(())
        });
        match result {
            Ok(()) => held.apply(e),
            Err(err) => {
                // A key or button press is one operation, so a refused event
                // put nothing down; typed characters go down and up in pairs.
                let _ = let_go(held, sink);
                return Err(err);
            }
        }
    }
    Ok(())
}

/// Let go of everything in `held` without any check; returns the names.
pub fn let_go(held: &mut Held, sink: &mut dyn Sink) -> Result<Vec<String>, String> {
    let names = held.names();
    let events = held.let_go_events();
    held.clear();
    for op in ops(&events)? {
        sink.send(&op)?;
    }
    Ok(names)
}

pub const BACKGROUND_REFUSAL: &str = "bad_command: background mode on Linux acts on elements only (press #N, type #N, focus #N); pointer and keys need drive mode";

/// Background and dry-run input: posts nothing. Drive mode gets a real backend.
pub struct ElementsOnly;

impl Input for ElementsOnly {
    fn name(&self) -> &'static str {
        "at-spi"
    }
    fn post(
        &mut self,
        _events: &[PlannedEvent],
        mode: Mode,
        _target: Option<TargetBinding>,
    ) -> Result<&'static str, String> {
        match mode {
            Mode::Background => Err(BACKGROUND_REFUSAL.into()),
            Mode::Drive => Err("bad_command: drive mode was not set up for this session".into()),
            Mode::DryRun | Mode::Guide => Err("bad_command: this mode posts nothing".into()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    use freefall_client_core::plan::Held;

    /// A fake X server: records what went out; `on` says which x is the
    /// target's; `focus` answers in turn (true once its list runs out).
    struct Fake {
        sent: Vec<Op>,
        cursor: (f64, f64),
        focus: std::cell::RefCell<Vec<bool>>,
    }

    impl Fake {
        fn new(focus: &[bool]) -> Fake {
            Fake {
                sent: Vec::new(),
                cursor: (10.0, 10.0),
                focus: std::cell::RefCell::new(focus.to_vec()),
            }
        }
    }

    impl Sink for Fake {
        fn send(&mut self, op: &Op) -> Result<(), String> {
            if let Op::Motion { x, y } = op {
                self.cursor = (*x, *y);
            }
            self.sent.push(op.clone());
            Ok(())
        }
        fn cursor(&self) -> Result<(f64, f64), String> {
            Ok(self.cursor)
        }
        fn on_target(&self, x: f64, _y: f64) -> bool {
            x < 100.0
        }
        fn focused(&self) -> bool {
            let mut f = self.focus.borrow_mut();
            if f.is_empty() { true } else { f.remove(0) }
        }
    }

    const ON: &dyn Fn(f64, f64) -> bool = &|x, _| x < 100.0;
    const YES: &dyn Fn() -> bool = &|| true;
    const NO: &dyn Fn() -> bool = &|| false;

    fn key(sym: u32, press: bool) -> Op {
        Op::Key { keysym: sym, press }
    }

    #[test]
    fn pointer_input_off_the_target_is_refused() {
        let off = (500.0, 0.0);
        assert_eq!(
            allowed(&Op::Motion { x: 500.0, y: 0.0 }, (10.0, 0.0), ON, YES),
            Err("off_target_window".into())
        );
        let press = Op::Button {
            button: Button::Left,
            press: true,
        };
        assert_eq!(allowed(&press, off, ON, YES), Err("off_target_window".into()));
        assert_eq!(
            allowed(&Op::Scroll { x_button: 5, count: 1 }, off, ON, YES),
            Err("off_target_window".into())
        );
        assert!(allowed(&press, (10.0, 0.0), ON, YES).is_ok());
        assert!(allowed(&Op::Motion { x: 50.0, y: 0.0 }, off, ON, YES).is_ok());
    }

    #[test]
    fn keys_need_the_target_in_front() {
        assert_eq!(
            allowed(&key(0x61, true), (10.0, 0.0), ON, NO),
            Err("off_target_window: the target app is not in front".into())
        );
        assert!(allowed(&key(0x61, true), (500.0, 0.0), ON, YES).is_ok());
    }

    #[test]
    fn releases_always_go_out() {
        let off = (500.0, 0.0);
        assert!(allowed(&key(0x61, false), off, ON, NO).is_ok());
        assert!(
            allowed(
                &Op::Button {
                    button: Button::Left,
                    press: false
                },
                off,
                ON,
                NO
            )
            .is_ok()
        );
        assert!(allowed(&Op::Sleep { ms: 5 }, off, ON, NO).is_ok());
    }

    #[test]
    fn a_refused_move_stops_the_click_after_it() {
        let mut fake = Fake::new(&[]);
        let mut held = Held::default();
        let click = [
            PlannedEvent::MouseMove { x: 500.0, y: 0.0 },
            PlannedEvent::MouseDown { button: Button::Left },
            PlannedEvent::MouseUp { button: Button::Left },
        ];
        assert_eq!(drive(&click, &mut held, &mut fake), Err("off_target_window".into()));
        assert!(fake.sent.is_empty(), "{:?}", fake.sent);
    }

    #[test]
    fn a_refusal_part_way_lets_go_of_what_the_batch_holds() {
        // ctrl+a, and the target loses focus before the a.
        let mut fake = Fake::new(&[true, false]);
        let mut held = Held::default();
        let chord = [
            PlannedEvent::KeyDown { key: "ctrl".into() },
            PlannedEvent::KeyDown { key: "a".into() },
            PlannedEvent::KeyUp { key: "a".into() },
            PlannedEvent::KeyUp { key: "ctrl".into() },
        ];
        let err = drive(&chord, &mut held, &mut fake).unwrap_err();
        assert!(err.starts_with("off_target_window"), "{err}");
        let ctrl = keysyms::keysym("ctrl").unwrap();
        assert_eq!(fake.sent, vec![key(ctrl, true), key(ctrl, false)]);
        assert!(held.is_empty());
    }

    #[test]
    fn typing_checks_the_target_before_every_character() {
        let mut fake = Fake::new(&[true, true, false]);
        let mut held = Held::default();
        let err = drive(&[PlannedEvent::Unicode { text: "abc".into() }], &mut held, &mut fake).unwrap_err();
        assert!(err.starts_with("off_target_window"), "{err}");
        assert_eq!(
            fake.sent,
            vec![key(0x61, true), key(0x61, false), key(0x62, true), key(0x62, false)]
        );
    }

    #[test]
    fn holds_carry_over_to_the_next_batch() {
        let mut fake = Fake::new(&[]);
        let mut held = Held::default();
        drive(&[PlannedEvent::KeyDown { key: "shift".into() }], &mut held, &mut fake).unwrap();
        assert_eq!(held.names(), vec!["shift".to_string()]);
    }

    #[test]
    fn scroll_commands_keep_the_page_direction() {
        // Public #322: `scroll X Y DX DY` is in screenshot pixels, DY > 0
        // down. 120 px (the brain's NOTCH_PX) are one click.
        use freefall_client_core::lines::parse;
        use freefall_client_core::plan::{Mapping, plan};

        let map = Mapping {
            region: [0.0, 0.0, 128.0, 96.0],
            frame: [128, 96],
        };
        let scroll = |s: &str| ops(&plan(&parse(s).unwrap(), &map).unwrap()).unwrap();
        assert_eq!(
            scroll("scroll 64 48 0 360")[1..],
            [Op::Scroll { x_button: 5, count: 3 }]
        );
        assert_eq!(
            scroll("scroll 64 48 80 -120")[1..],
            [
                Op::Scroll { x_button: 4, count: 1 },
                Op::Scroll { x_button: 7, count: 1 },
            ]
        );
        assert_eq!(scroll("scroll 64 48 0 3")[1..], [Op::Scroll { x_button: 5, count: 1 }]);
        assert_eq!(
            scroll("scroll 64 48 -80000 0")[1..],
            [Op::Scroll {
                x_button: 6,
                count: 100
            }]
        );
    }

    #[test]
    fn events_to_ops() {
        let ev = vec![
            PlannedEvent::MouseMove { x: 10.5, y: 20.5 },
            PlannedEvent::MouseDown { button: Button::Left },
            PlannedEvent::MouseUp { button: Button::Left },
            PlannedEvent::Scroll { dx: 0, dy: -6 },
            PlannedEvent::KeyDown { key: "ctrl".into() },
            PlannedEvent::KeyUp { key: "ctrl".into() },
            PlannedEvent::Unicode { text: "é\n".into() },
            PlannedEvent::Sleep { ms: 5 },
        ];
        let o = ops(&ev).unwrap();
        assert_eq!(o[0], Op::Motion { x: 10.5, y: 20.5 });
        assert_eq!(o[3], Op::Scroll { x_button: 5, count: 2 });
        assert_eq!(
            o[4],
            Op::Key {
                keysym: 0xffe3,
                press: true
            }
        );
        assert_eq!(
            &o[6..10],
            &[
                Op::Key {
                    keysym: 0xe9,
                    press: true
                },
                Op::Key {
                    keysym: 0xe9,
                    press: false
                },
                Op::Key {
                    keysym: 0xff0d,
                    press: true
                },
                Op::Key {
                    keysym: 0xff0d,
                    press: false
                },
            ]
        );
        assert!(ops(&[PlannedEvent::KeyDown { key: "hyper".into() }]).is_err());
        assert!(ops(&[PlannedEvent::Unicode { text: "\u{7}".into() }]).is_err());
    }

    #[test]
    fn background_never_posts_coordinates() {
        let mut i = ElementsOnly;
        let r = i.post(&[PlannedEvent::MouseMove { x: 1.0, y: 1.0 }], Mode::Background, None);
        assert_eq!(r, Err(BACKGROUND_REFUSAL.into()));
        assert!(i.post(&[], Mode::Guide, None).is_err());
    }
}
