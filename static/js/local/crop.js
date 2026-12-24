// Crop, in the browser: app/actions/crop.py. Only each page's /CropBox
// changes, written back with qpdf --update-from-json.
const LocalCrop = {
  DEFAULTS: { top: 0 , right: 0 , bottom: 0 , left: 0 , unit: "mm" , pages: "all" },
  POINTS: { mm: 72 / 25.4 , in: 72 , pt: 1 },
  SMALLEST: 9,

  cropped( box , turned , seen ) {
    const [ x0 , x1 ] = [ Math.min( box[ 0 ] , box[ 2 ] ) , Math.max( box[ 0 ] , box[ 2 ] ) ];
    const [ y0 , y1 ] = [ Math.min( box[ 1 ] , box[ 3 ] ) , Math.max( box[ 1 ] , box[ 3 ] ) ];
    const quarters = ( ( Math.trunc( turned / 90 ) % 4 ) + 4 ) % 4;
    const [ top , right , bottom , left ] = [ 0 , 1 , 2 , 3 ].map( ( side ) => seen[ ( side + quarters ) % 4 ] );
    const result = [ x0 + left , y0 + bottom , x1 - right , y1 - top ];
    if ( result[ 2 ] - result[ 0 ] < this.SMALLEST || result[ 3 ] - result[ 1 ] < this.SMALLEST ) throw new Error( "crop_too_much" );
    return result.map( ( value ) => Number( value.toFixed( 3 ) ) );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const seen = [ options.top , options.right , options.bottom , options.left ].map( ( value ) => value * this.POINTS[ options.unit ] );
    if ( !seen.some( Boolean ) ) throw new Error( "margins_needed" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const chosen = LocalPages.parse( options.pages , pageCount );
    const pdf = new WmPdf( qpdf.json( [ "--json=2" , "--json-key=pages" , "--json-key=qpdf" , "--json-stream-data=none" , source ] ) );
    for ( const index of chosen ) {
      const ref = pdf.pageRefs[ index ];
      const box = ( pdf.inherited( ref , "/CropBox" ) || pdf.inherited( ref , "/MediaBox" ) ).map( ( one ) => pdf.resolve( one ) );
      pdf.resolve( ref )[ "/CropBox" ] = this.cropped( box , pdf.inherited( ref , "/Rotate" ) || 0 , seen );
      pdf.touch( ref );
    }
    const target = work + "/" + ( hooks.prefix || "" ) + "cropped.pdf";
    await qpdf.update( source , pdf.update() , target );
    const name = LocalPages.stem( sourceName ) + " - cropped.pdf";
    await hooks.output( name , target , { pages: pageCount , first_page: 1 , last_page: pageCount , title: "" } );
    hooks.progress( 1 , name );
    return { pages: chosen.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalCrop };
