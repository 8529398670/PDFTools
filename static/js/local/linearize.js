// Fast web view, in the browser: app/actions/linearize.py.
const LocalLinearize = {
  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const target = work + "/" + ( hooks.prefix || "" ) + "web.pdf";
    await qpdf.prepare( target );
    qpdf.ok( [ source , "--linearize" , target ] );
    return { pages: await LocalDrawing.handOver( target , hooks , pageCount , sourceName , "fast web view" ) };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalLinearize };
