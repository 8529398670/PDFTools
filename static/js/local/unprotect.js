// Unprotect, in the browser: app/actions/unprotect.py with qpdf's --decrypt.
// The password never leaves this device.
const LocalUnprotect = {
  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const password = options.password || "";
    const counted = qpdf.run( [ "--show-npages" , "--password=" + password , source ] );
    if ( counted.code !== 0 && counted.code !== 3 ) {
      const error = LocalSplit.unreadable( counted );
      throw error.message === "password" ? new Error( password ? "wrong_password" : "password_needed" ) : error;
    }
    // --is-encrypted exits with 0 for yes and 2 for no.
    if ( qpdf.run( [ "--is-encrypted" , source ] ).code === 2 ) throw new Error( "not_protected" );
    const pageCount = Number( counted.out.trim() );
    const target = work + "/" + ( hooks.prefix || "" ) + "unlocked.pdf";
    await qpdf.prepare( target );
    qpdf.ok( [ source , "--password=" + password , "--decrypt" , "--decode-level=none" , "--object-streams=preserve" , target ] );
    const name = LocalPages.stem( sourceName ) + " - unlocked.pdf";
    await hooks.output( name , target , { pages: pageCount , first_page: 1 , last_page: pageCount , title: "" } );
    hooks.progress( 1 , name );
    return { pages: pageCount };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalUnprotect };
