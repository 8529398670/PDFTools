// Reverse pages, in the browser: app/actions/reverse_pages.py.
const LocalReverse = {
  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const target = work + "/" + ( hooks.prefix || "" ) + "reversed.pdf";
    await qpdf.prepare( target );
    qpdf.ok( [ source , "--pages" , "." , "z-1" , "--" , target ] );
    return { pages: await LocalDrawing.handOver( target , hooks , pageCount , sourceName , "reversed" ) };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalReverse };
