// ui-ux 5: what Android's hardware back (and the edge swipe) does, in priority order.
// Pure, so the rules are unit-tested. main.js carries out the returned action.
//   confirm-open     a confirm sheet is up          -> close it (= Cancel)
//   cropper/success  an overlay step is up          -> close it
//   sheet            Settings / avatar sheet open   -> close it
//   flow             delete / date preferences / password flow -> close it
//   editor           a Home editor is expanded      -> close it (asks first if unsaved)
//   welcome          on slide 2+ -> previous slide; slide 1 -> exit confirm
//   signup           signup step 2+ -> previous step
//   pop              an inner screen                -> previous screen
//   home-tab         another primary tab            -> Home
//   exit             Home / sign-in                 -> "Exit DhaShu?"
export function decideBack(s) {
  if (s.fullscreen) return 'exit-fullscreen';    // dec3 phone fixes E4: Back leaves a full-screen video, back to inline
  if (s.confirmOpen) return 'close-confirm';
  if (s.cropperOpen) return 'close-cropper';
  if (s.successOpen) return 'close-success';
  if (s.sheetOpen) return 'close-sheet';
  if (s.flowOpen) return 'close-flow';
  if (s.editorOpen) return 'close-editor';
  if (s.otpOpen) return 'close-otp';            // sign-in code step -> back to the phone step
  if (s.welcomeIndex > 0) return 'welcome-prev';
  if (s.signupStep > 0) return 'signup-prev';
  if (s.depth > 1) return 'pop';
  if (s.signedIn && s.currentKey && s.currentKey !== 'dashboard') return 'home-tab';
  return 'exit';
}
