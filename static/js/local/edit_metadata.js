// Edit a PDF's details, in the browser: app/actions/edit_metadata.py.
const LocalMetadata = {
  DEFAULTS: { title: "" , author: "" , subject: "" , keywords: "" , clear: false },
  FIELDS: { title: "/Title" , author: "/Author" , subject: "/Subject" , keywords: "/Keywords" },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const given = Object.entries( this.FIELDS ).map( ( [ field , key ] ) => [ key , options[ field ].trim() ] ).filter( ( [ , value ] ) => value );
    if ( !given.length && !options.clear ) throw new Error( "details_needed" );
    const pdf = LocalDrawing.open( qpdf , source );
    const trailer = pdf.objects.trailer.value;
    const info = Object.assign( {} , options.clear ? {} : pdf.resolve( trailer[ "/Info" ] ) || {} );
    given.forEach( ( [ key , value ] ) => { info[ key ] = "u:" + value; } );
    trailer[ "/Info" ] = pdf.add( info );
    pdf.trailerChanged = true;
    const root = LocalDrawing.root( pdf );
    delete root[ "/Metadata" ];
    pdf.touch( root );
    return { pages: await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , "details" ) , set: given.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalMetadata };
