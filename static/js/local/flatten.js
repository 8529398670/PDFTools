// Flatten, in the browser: app/actions/flatten.py, qpdf's own flattening.
const LocalFlatten = {
  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const target = work + "/" + ( hooks.prefix || "" ) + "flat.pdf";
    await qpdf.prepare( target );
    qpdf.ok( [ source , "--generate-appearances" , "--flatten-annotations=all" , target ] );
    return { pages: await LocalDrawing.handOver( target , hooks , pageCount , sourceName , "flattened" ) };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalFlatten };
