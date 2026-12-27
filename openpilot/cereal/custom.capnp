using Cxx = import "/include/c++.capnp";
$Cxx.namespace("cereal");

@0xb526ba661d550a59;

# custom.capnp: a home for empty structs reserved for custom forks
# These structs are guaranteed to remain reserved and empty in mainline
# cereal, so use these if you want custom events in your fork.

# DO rename the structs
# DON'T change the identifier (e.g. @0x81c2f05a394cf4af)

struct DrowsinessState @0x81c2f05a394cf4af {
  # everything here covers the time since the last break
  driveTime @0 :Float32;  # seconds
  night @1 :Bool;
  breakReminder @2 :Bool;  # true in one message per reminder

  sleepAlert @10 :SleepAlert;
  enum SleepAlert {
    none @0;
    warning @1;
    critical @2;
  }

  # share of the last 5 minutes with the head tipped back and the eyes nearly closed
  drowsyFraction @11 :Float32;
  drowsyReminder @12 :Bool;  # true in one message per reminder

  eyesClosedCheck @13 :EyesClosedCheck;
  enum EyesClosedCheck {
    learning @0;  # needs more time with the eyes visible
    ready @1;
    unavailable @2;  # open eyes already score too close to closed ones, common in the dark
  }
  openEyeLevel @14 :Float32;  # the driver's usual closed-eye score, 0 while learning

  # logged for tuning, not used for alerts
  eyesObserved @3 :Float32;  # share of the last 3 minutes with both eyes visible
  eyeClosure @4 :Float32;  # share of that visible time with eyes closed (PERCLOS)
  eyeClosureValid @5 :Bool;
  eyeClosureBaseline @6 :Float32;  # the same share over the first 10 minutes
  eyeClosureBaselineValid @7 :Bool;
  longBlinkCount @8 :UInt32;  # closures of 0.5s or longer
  sleepEpisodeCount @9 :UInt32;  # sleep detections that ended before a driver monitoring alert
}

struct CustomReserved1 @0xaedffd8f31e7b55d {
}

struct CustomReserved2 @0xf35cc4560bbf6ec2 {
}

struct CustomReserved3 @0xda96579883444c35 {
}

struct CustomReserved4 @0x80ae746ee2596b11 {
}

struct CustomReserved5 @0xa5cd762cd951a455 {
}

struct CustomReserved6 @0xf98d843bfd7004a3 {
}

struct CustomReserved7 @0xb86e6369214c01c8 {
}

struct CustomReserved8 @0xf416ec09499d9d19 {
}

struct CustomReserved9 @0xa1680744031fdb2d {
}

struct CustomReserved10 @0xcb9fd56c7057593a {
}

struct CustomReserved11 @0xc2243c65e0340384 {
}

struct CustomReserved12 @0x9ccdc8676701b412 {
}

struct CustomReserved13 @0xcd96dafb67a082d0 {
}

struct CustomReserved14 @0xb057204d7deadf3f {
}

struct CustomReserved15 @0xbd443b539493bc68 {
}

struct CustomReserved16 @0xfc6241ed8877b611 {
}

struct CustomReserved17 @0xa30662f84033036c {
}

struct CustomReserved18 @0xc86a3d38d13eb3ef {
}

struct CustomReserved19 @0xa4f1eb3323f5f582 {
}
