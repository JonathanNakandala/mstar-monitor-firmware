//! The front-end frame parser and answer table, byte level. No firmware. The request below is the frame the
//! PM 8051 of the KTC M27P20P and the GP27U sends for the application's hello.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_devices::codec::{Reader, Writer};
use emu_devices::front_end::{Answer, Frame, FrameError, FrameParser, FrontEnd, MAX_FRAME, checksum, encode};

const HELLO: [u8; 7] = [0x00, 0x07, 0x00, 0x70, 0xff, 0x01, 0x89];

fn feed(p: &mut FrameParser, bytes: &[u8]) -> Vec<Result<Frame, FrameError>> {
    bytes.iter().filter_map(|b| p.push(*b)).collect()
}

fn ktc() -> FrontEnd {
    FrontEnd::new(vec![Answer { class: 0x70, command: 0xff, payload: vec![0, 0, 0, 0x29] }])
}

fn send(fe: &mut FrontEnd, bytes: &[u8]) -> Vec<u8> {
    bytes.iter().flat_map(|b| fe.on_byte(*b)).collect()
}

#[test]
fn the_hello_request_is_a_good_frame() {
    let mut p = FrameParser::new();
    let got = feed(&mut p, &HELLO);
    assert_eq!(got, vec![Ok(Frame { seq: 0, class: 0x70, command: 0xff, header: 1, payload: vec![] })]);
    assert!(p.pending().is_empty());
    assert_eq!(encode(0, 0x70, 0xff, 1, &[]), HELLO);
}

#[test]
fn a_bad_checksum_is_reported_and_the_frame_dropped() {
    let mut bad = HELLO;
    bad[6] ^= 1;
    let mut p = FrameParser::new();
    assert_eq!(feed(&mut p, &bad), vec![Err(FrameError::BadChecksum(bad.to_vec()))]);
    // The next frame parses: nothing of the bad one is left over.
    assert_eq!(feed(&mut p, &HELLO).len(), 1);
}

#[test]
fn a_length_outside_the_range_is_reported() {
    let mut p = FrameParser::new();
    assert_eq!(feed(&mut p, &[0x00, 0x06]), vec![Err(FrameError::BadLength(6))]);
    assert_eq!(feed(&mut p, &[0x00, 0x00]), vec![Err(FrameError::BadLength(0))]);
    let big = (MAX_FRAME + 1) as u16;
    assert_eq!(feed(&mut p, &big.to_be_bytes()), vec![Err(FrameError::BadLength(MAX_FRAME + 1))]);
    assert!(p.pending().is_empty());
}

#[test]
fn a_frame_split_across_bytes_completes_on_the_last_byte() {
    let frame = encode(5, 0x20, 0x0c, 3, &[1, 2, 3, 4, 5]);
    let mut p = FrameParser::new();
    for (i, b) in frame.iter().enumerate() {
        let r = p.push(*b);
        if i + 1 < frame.len() {
            assert!(r.is_none(), "byte {i}");
            assert_eq!(p.pending().len(), i + 1);
        } else {
            let f = r.unwrap().unwrap();
            assert_eq!((f.seq, f.class, f.command, f.header, f.payload), (5, 0x20, 0x0c, 3, vec![1, 2, 3, 4, 5]));
        }
    }
}

#[test]
fn back_to_back_frames_are_separated_by_their_length() {
    let mut bytes = encode(0, 0x70, 0xff, 1, &[]);
    bytes.extend(encode(1, 0x20, 0x00, 0, &[9; 40]));
    bytes.extend(encode(2, 0x40, 0x01, 0, &[]));
    let got: Vec<Frame> = feed(&mut FrameParser::new(), &bytes).into_iter().map(Result::unwrap).collect();
    assert_eq!(got.iter().map(|f| (f.seq, f.class)).collect::<Vec<_>>(), vec![(0, 0x70), (1, 0x20), (2, 0x40)]);
    assert_eq!(got[1].payload.len(), 40);
}

#[test]
fn the_checksum_makes_the_frame_sum_to_zero() {
    for payload in [&[][..], &[0xff; 3], &[1, 2, 3, 4, 5, 6, 7, 8]] {
        let f = encode(0x11, 0x22, 0x33, 0x44, payload);
        assert_eq!(f.iter().fold(0u8, |a, b| a.wrapping_add(*b)), 0);
        assert_eq!(checksum(&f[..f.len() - 1]), *f.last().unwrap());
    }
}

#[test]
fn the_hello_is_answered_with_the_mirror_frame_and_the_board_word() {
    let reply = send(&mut ktc(), &HELLO);
    // The reply the PM's own receiver accepted with status 0x10 in the pre-check.
    assert_eq!(reply, vec![0x00, 0x0b, 0x00, 0x70, 0xff, 0x01, 0x00, 0x00, 0x00, 0x29, 0x5c]);
}

#[test]
fn the_reply_echoes_sequence_class_command_and_header() {
    let mut fe = FrontEnd::new(vec![Answer { class: 0x70, command: 0xff, payload: vec![0, 0, 0, 0x20] }]);
    let reply = send(&mut fe, &encode(0x42, 0x70, 0xff, 7, &[]));
    assert_eq!(&reply[2..6], &[0x42, 0x70, 0xff, 7]);
    assert_eq!(reply.iter().fold(0u8, |a, b| a.wrapping_add(*b)), 0);
}

#[test]
fn an_unknown_class_gets_no_reply_and_is_counted() {
    let mut fe = ktc();
    assert!(send(&mut fe, &encode(0, 0x20, 0x0c, 0, &[1, 2])).is_empty());
    assert!(send(&mut fe, &encode(1, 0x70, 0x01, 1, &[])).is_empty());
    assert_eq!(fe.unanswered(), 2);
    assert_eq!(fe.frames().len(), 2);
    assert!(fe.frames().iter().all(|l| !l.answered));
    assert_eq!(fe.frames()[0].frame.payload, vec![1, 2]);
    // The hello still works afterwards and is not counted as unanswered.
    assert!(!send(&mut fe, &HELLO).is_empty());
    assert_eq!((fe.unanswered(), fe.frames().len()), (2, 3));
}

#[test]
fn corrupt_frames_get_no_reply_and_are_counted_apart() {
    let mut fe = ktc();
    let mut bad = HELLO;
    bad[2] ^= 0x10;
    assert!(send(&mut fe, &bad).is_empty());
    assert!(send(&mut fe, &[0, 3]).is_empty());
    assert_eq!((fe.bad_checksums(), fe.bad_lengths(), fe.unanswered(), fe.frames().len()), (1, 1, 0, 0));
}

#[test]
fn a_scripted_reply_answers_an_unknown_class_and_the_latest_script_wins() {
    let mut fe = ktc();
    fe.script(0x30, 0x07, &[1, 2]);
    let reply = send(&mut fe, &encode(3, 0x30, 0x07, 0, &[]));
    assert_eq!(reply, encode(3, 0x30, 0x07, 0, &[1, 2]));
    fe.script(0x30, 0x07, &[9]);
    assert_eq!(send(&mut fe, &encode(4, 0x30, 0x07, 0, &[])), encode(4, 0x30, 0x07, 0, &[9]));
    // A script may also override the table's own row.
    fe.script(0x70, 0xff, &[0, 0, 0, 1]);
    assert_eq!(send(&mut fe, &HELLO), encode(0, 0x70, 0xff, 1, &[0, 0, 0, 1]));
    assert_eq!(fe.unanswered(), 0);
}

#[test]
fn run_state_round_trips_with_a_partial_frame() {
    let mut fe = ktc();
    send(&mut fe, &encode(0, 0x20, 0x0c, 0, &[1]));
    send(&mut fe, &HELLO[..4]);
    let mut w = Writer::new();
    fe.encode_state(&mut w);
    let bytes = w.finish();
    let mut other = ktc();
    other.decode_state(&mut Reader::new(&bytes)).unwrap();
    assert_eq!(other.frames(), fe.frames());
    assert_eq!(other.unanswered(), 1);
    // The partial hello completes on the restored side.
    assert_eq!(send(&mut other, &HELLO[4..]).len(), 11);
    assert!(other.decode_state(&mut Reader::new(&bytes[..bytes.len() - 1])).is_err());
}
